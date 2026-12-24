from __future__ import annotations

from typing import Any, Optional

from society_ledger.db_common import utc_now
from society_ledger.loan_history import build_loan_history

class LoanMethods:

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
            return dict(row)

    def update_loan(self, loan_id: int, updates: dict[str, Any]) -> Optional[dict[str, Any]]:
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
            return dict(row)

    def delete_loan(self, loan_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM loans WHERE id = ?", (loan_id,))
            return cur.rowcount > 0
