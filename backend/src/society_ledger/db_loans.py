from __future__ import annotations

from calendar import monthrange
from datetime import date
from typing import Any, Optional

from society_ledger.calculator import calculate_monthly_interest
from society_ledger.db_common import utc_now
from society_ledger.loan_history import build_loan_history

class LoanMethods:

    def get_member_loan_schedule(self, member_id: int) -> dict[str, Any]:
        with self._connect() as conn:
            member = conn.execute(
                "SELECT id, sr_no, name FROM members WHERE id = ?", (member_id,)
            ).fetchone()
            if not member:
                return {}
            loans = [
                dict(row) for row in conn.execute(
                    """
                    SELECT l.*, m.year, m.month
                    FROM loans l JOIN months m ON m.id = l.month_id
                    WHERE l.member_id = ? AND l.status IN ('APPROVED', 'DISBURSED')
                    ORDER BY m.year, m.month, l.id
                    """,
                    (member_id,),
                ).fetchall()
            ]
            payments = [
                dict(row) for row in conn.execute(
                    """
                    SELECT e.repaid_amount, e.interest, m.year, m.month
                    FROM ledger_entries e JOIN months m ON m.id = e.month_id
                    WHERE e.member_id = ?
                    """,
                    (member_id,),
                ).fetchall()
            ]

        settings = self.get_settings()
        rate = float(settings.get("monthly_interest_rate_pct", "1.0"))
        rounding = settings.get("interest_rounding", "nearest")
        interest_basis = settings.get("interest_basis", "opening")
        due_day = min(31, max(1, int(settings.get("due_day", "20"))))
        scheduled_by_month: dict[int, dict[str, int]] = {}
        unscheduled_balance = 0
        last_ordinal = 0

        for loan in loans:
            term = int(loan.get("term_months") or 0)
            amount = int(loan["amount"])
            if term <= 0:
                unscheduled_balance += amount
                continue
            principal_base, principal_remainder = divmod(amount, term)
            outstanding = amount
            disbursement_ordinal = int(loan["year"]) * 12 + int(loan["month"])
            for installment_no in range(1, term + 1):
                principal = principal_base + (1 if installment_no <= principal_remainder else 0)
                interest = calculate_monthly_interest(
                    outstanding,
                    rate,
                    repaid_amount=principal,
                    interest_basis=interest_basis,
                    rounding=rounding,
                )
                ordinal = disbursement_ordinal + installment_no
                installment = scheduled_by_month.setdefault(
                    ordinal, {"principal_due": 0, "interest_due": 0}
                )
                installment["principal_due"] += principal
                installment["interest_due"] += interest
                outstanding -= principal
                last_ordinal = max(last_ordinal, ordinal)

        actual_by_month: dict[int, dict[str, int]] = {}
        for payment in payments:
            ordinal = int(payment["year"]) * 12 + int(payment["month"])
            actual = actual_by_month.setdefault(ordinal, {"principal_paid": 0, "interest_paid": 0})
            actual["principal_paid"] += int(payment["repaid_amount"] or 0)
            actual["interest_paid"] += int(payment["interest"] or 0)

        today = date.today()
        installments = []
        overdue_total = 0
        for ordinal in sorted(scheduled_by_month):
            year = (ordinal - 1) // 12
            month = (ordinal - 1) % 12 + 1
            principal_due, interest_due = (
                scheduled_by_month[ordinal]["principal_due"],
                scheduled_by_month[ordinal]["interest_due"],
            )
            actual = actual_by_month.get(ordinal, {})
            principal_paid = min(principal_due, actual.get("principal_paid", 0))
            interest_paid = min(interest_due, actual.get("interest_paid", 0))
            principal_overdue = max(0, principal_due - principal_paid)
            interest_overdue = max(0, interest_due - interest_paid)
            due_date = date(year, month, min(due_day, monthrange(year, month)[1]))
            is_due = due_date <= today
            if principal_overdue == 0 and interest_overdue == 0:
                status = "PAID"
            elif not is_due:
                status = "UPCOMING"
            elif principal_paid or interest_paid:
                status = "PARTIAL"
            else:
                status = "OVERDUE"
            if status == "OVERDUE" or status == "PARTIAL":
                overdue_total += principal_overdue + interest_overdue
            installments.append(
                {
                    "year": year,
                    "month": month,
                    "due_date": due_date.isoformat(),
                    "principal_due": principal_due,
                    "interest_due": interest_due,
                    "principal_paid": principal_paid,
                    "interest_paid": interest_paid,
                    "overdue_amount": (
                        principal_overdue + interest_overdue if is_due else 0
                    ),
                    "status": status,
                }
            )

        return {
            "member": dict(member),
            "installments": installments,
            "overdue_amount": overdue_total,
            "scheduled_payoff_year": (last_ordinal - 1) // 12 if last_ordinal else None,
            "scheduled_payoff_month": (last_ordinal - 1) % 12 + 1 if last_ordinal else None,
            "unscheduled_loan_balance": unscheduled_balance,
            "note": "Recorded principal and interest are pooled by member and month; installment status is indicative.",
        }

    def get_loan_history(self) -> dict[str, Any]:
        with self._connect() as conn:
            members = [
                dict(row) for row in conn.execute(
                    "SELECT id, sr_no, name FROM members ORDER BY sr_no, id"
                ).fetchall()
            ]
            loan_rows = [
                dict(row) for row in conn.execute(
                    """
                    SELECT l.*, mb.sr_no, mb.name, m.year, m.month
                    FROM loans l
                    JOIN members mb ON mb.id = l.member_id
                    JOIN months m ON m.id = l.month_id
                    ORDER BY m.year DESC, m.month DESC, l.id DESC
                    """
                ).fetchall()
            ]
            ledger_rows = [
                dict(row) for row in conn.execute(
                    """
                    SELECT e.member_id, e.original_loan_amount, e.opening_loan_balance,
                           e.closing_loan_balance, m.year, m.month
                    FROM ledger_entries e
                    JOIN months m ON m.id = e.month_id
                    ORDER BY m.year, m.month
                    """
                ).fetchall()
            ]
            latest_month = conn.execute(
                "SELECT id FROM months ORDER BY year DESC, month DESC LIMIT 1"
            ).fetchone()
            current_disbursements = {}
            if latest_month:
                current_disbursements = {
                    int(row["member_id"]): int(row["amount"])
                    for row in conn.execute(
                        """
                        SELECT member_id, SUM(amount) AS amount
                        FROM loans
                        WHERE month_id = ? AND status IN ('APPROVED', 'DISBURSED')
                        GROUP BY member_id
                        """,
                        (latest_month["id"],),
                    ).fetchall()
                }

        return build_loan_history(members, loan_rows, ledger_rows, current_disbursements)

    def create_loan(
        self,
        month_id: int,
        member_id: int,
        amount: int,
        term_months: int = 0,
        purpose: str = "",
        status: str = "REQUESTED",
        approvals_count: int = 0,
        actor: str = "Local operator",
    ) -> dict[str, Any]:
        disbursed_at = utc_now() if status in ("APPROVED", "DISBURSED") else ""
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO loans (month_id, member_id, amount, term_months, purpose, status, approvals_count, disbursed_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (month_id, member_id, int(amount), int(term_months), purpose.strip(), status, int(approvals_count), disbursed_at, utc_now()),
            )
            row = conn.execute(
                """
                SELECT l.*, mb.name AS member_name, mb.sr_no AS sr_no
                FROM loans l
                JOIN members mb ON mb.id = l.member_id
                WHERE l.id = ?
                """,
                (cur.lastrowid,),
            ).fetchone()
            loan = dict(row)
            self._record_audit(
                conn,
                actor,
                "loan",
                loan["id"],
                loan["member_name"],
                "created",
                None,
                {
                    key: loan[key]
                    for key in ("amount", "term_months", "purpose", "status", "disbursed_at")
                },
            )
            return loan

    def update_loan(
        self, loan_id: int, updates: dict[str, Any], actor: str = "Local operator"
    ) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
            if not existing:
                return None
            new_status = updates.get("status", existing["status"])
            new_votes = updates.get("approvals_count", existing["approvals_count"])
            disbursed_at = existing["disbursed_at"]
            if new_status in ("APPROVED", "DISBURSED") and not disbursed_at:
                disbursed_at = utc_now()
            conn.execute(
                "UPDATE loans SET status = ?, approvals_count = ?, disbursed_at = ? WHERE id = ?",
                (new_status, int(new_votes), disbursed_at, loan_id),
            )
            row = conn.execute(
                """
                SELECT l.*, mb.name AS member_name, mb.sr_no AS sr_no
                FROM loans l
                JOIN members mb ON mb.id = l.member_id
                WHERE l.id = ?
                """,
                (loan_id,),
            ).fetchone()
            loan = dict(row)
            previous = dict(existing)
            audit_fields = ("amount", "term_months", "purpose", "status", "approvals_count", "disbursed_at")
            old_value = {key: previous[key] for key in audit_fields}
            new_value = {key: loan[key] for key in audit_fields}
            if old_value != new_value:
                self._record_audit(
                    conn,
                    actor,
                    "loan",
                    loan_id,
                    loan["member_name"],
                    "updated",
                    old_value,
                    new_value,
                )
            return loan

    def delete_loan(self, loan_id: int, actor: str = "Local operator") -> bool:
        with self._connect() as conn:
            existing = conn.execute(
                """
                SELECT l.*, mb.name AS member_name
                FROM loans l JOIN members mb ON mb.id = l.member_id
                WHERE l.id = ?
                """,
                (loan_id,),
            ).fetchone()
            if not existing:
                return False
            cur = conn.execute("DELETE FROM loans WHERE id = ?", (loan_id,))
            if cur.rowcount:
                loan = dict(existing)
                self._record_audit(
                    conn,
                    actor,
                    "loan",
                    loan_id,
                    loan["member_name"],
                    "deleted",
                    {
                        key: loan[key]
                        for key in ("amount", "term_months", "purpose", "status", "disbursed_at")
                    },
                    None,
                )
            return cur.rowcount > 0
