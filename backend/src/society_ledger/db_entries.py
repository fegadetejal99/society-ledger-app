"""Ledger-entry reads, calculations, and monthly sheet assembly."""

from __future__ import annotations

from typing import Any, Optional

from society_ledger.calculator import (
    calculate_carry_forward,
    calculate_closing_balance,
    calculate_days_late,
    calculate_late_fine,
    calculate_month_summary,
    calculate_monthly_interest,
    calculate_row_total,
    calculate_rollover_carry_forward,
)
from society_ledger.db_common import utc_now


class EntryMethods:
    def upsert_entry(
        self,
        month_id: int,
        member_id: int,
        share: Optional[int] = None,
        original_loan_amount: Optional[int] = None,
        opening_loan_balance: Optional[int] = None,
        repaid_amount: Optional[int] = None,
        interest: Optional[int] = None,
        fine: Optional[int] = None,
        paid_amount: Optional[int] = None,
        total_share: Optional[int] = None,
        paid_status: Optional[str] = None,
        payment_method: Optional[str] = None,
        payment_date: Optional[str] = None,
        opening_credit: Optional[int] = None,
        opening_due: Optional[int] = None,
        closing_credit: Optional[int] = None,
        closing_due: Optional[int] = None,
        remark: Optional[str] = None,
        auto_calc: bool = True,
        actor: str = "Local operator",
    ) -> dict[str, Any]:
        settings = self.get_settings()
        rate_pct = float(settings.get("monthly_interest_rate_pct", "1.0"))
        interest_basis = settings.get("interest_basis", "opening")
        interest_rounding = settings.get("interest_rounding", "nearest")
        fine_per_day = float(settings.get("fine_per_day", "10"))
        due_day = int(settings.get("due_day", "20"))
        default_share = int(settings.get("monthly_share", "1000"))

        with self._connect() as conn:
            month_row = conn.execute(
                "SELECT year, month, status FROM months WHERE id = ?", (month_id,)
            ).fetchone()
            if not month_row:
                raise ValueError("Month not found.")
            if month_row["status"] == "CLOSED":
                raise ValueError("This month is closed; ledger entries cannot be changed.")
            existing = conn.execute(
                "SELECT * FROM ledger_entries WHERE month_id = ? AND member_id = ?",
                (month_id, member_id),
            ).fetchone()
            base = dict(existing) if existing else {
                "share": default_share,
                "original_loan_amount": 0,
                "opening_loan_balance": 0,
                "repaid_amount": 0,
                "interest": 0,
                "fine": 0,
                "paid_amount": 0,
                "total_share": default_share,
                "paid_status": "PENDING",
                "payment_method": "",
                "payment_date": "",
                "opening_credit": 0,
                "opening_due": 0,
                "closing_credit": 0,
                "closing_due": 0,
                "remark": "",
            }

            new_share = int(share) if share is not None else int(base["share"])
            new_orig = (
                int(original_loan_amount)
                if original_loan_amount is not None
                else int(base["original_loan_amount"])
            )
            new_open = (
                int(opening_loan_balance)
                if opening_loan_balance is not None
                else int(base["opening_loan_balance"])
            )
            new_repaid = int(repaid_amount) if repaid_amount is not None else int(base["repaid_amount"])
            if new_open < 0:
                raise ValueError("Outstanding loan balance cannot be negative.")
            if new_repaid < 0 or new_repaid > new_open:
                raise ValueError("Principal repayment cannot exceed the outstanding loan balance.")
            new_total_share = int(total_share) if total_share is not None else int(base["total_share"])
            new_method = payment_method if payment_method is not None else str(base["payment_method"])
            new_pay_date = payment_date if payment_date is not None else str(base.get("payment_date") or "")
            new_open_credit = int(opening_credit) if opening_credit is not None else int(base.get("opening_credit") or 0)
            new_open_due = int(opening_due) if opening_due is not None else int(base.get("opening_due") or 0)
            new_remark = remark if remark is not None else str(base["remark"])

            if fine is not None:
                new_fine = int(fine)
            elif auto_calc and payment_date is not None and month_row:
                days_late = calculate_days_late(new_pay_date, month_row["year"], month_row["month"], due_day)
                new_fine = calculate_late_fine(days_late, fine_per_day)
            else:
                new_fine = int(base["fine"])

            if interest is not None:
                new_interest = int(interest)
            elif auto_calc:
                new_interest = calculate_monthly_interest(
                    new_open,
                    rate_pct,
                    repaid_amount=new_repaid,
                    interest_basis=interest_basis,
                    rounding=interest_rounding,
                )
            else:
                new_interest = int(base["interest"])

            new_closing = calculate_closing_balance(new_open, new_repaid)
            new_total = calculate_row_total(
                new_share, new_repaid, new_interest, new_fine,
                opening_due=new_open_due, opening_credit=new_open_credit,
            )

            if paid_amount is not None:
                new_paid = int(paid_amount)
                if new_paid < 0:
                    raise ValueError("Amount received cannot be negative.")
                interest_ceiling = calculate_monthly_interest(
                    new_open,
                    rate_pct,
                    interest_basis="opening",
                    rounding=interest_rounding,
                )
                max_received = max(0, new_share + new_open + interest_ceiling + new_fine + new_open_due)
                if new_paid > max_received:
                    raise ValueError(
                        "Amount received cannot exceed the member share, outstanding loan, monthly interest, and fine/dues."
                    )
                if new_paid > new_total:
                    raise ValueError("Amount received cannot exceed the current total payable.")
            else:
                new_paid = int(base["paid_amount"])

            new_status = "PAID" if new_paid > 0 and new_paid >= new_total else "PENDING"
            if paid_status == "PAID" and new_status != "PAID":
                raise ValueError("Record the full amount due before marking the entry as paid.")

            # Compute carry-forward credit/due if explicitly passed OR paid_amount differs from total
            if closing_credit is not None or closing_due is not None:
                new_close_credit = int(closing_credit) if closing_credit is not None else int(base.get("closing_credit") or 0)
                new_close_due = int(closing_due) if closing_due is not None else int(base.get("closing_due") or 0)
            elif paid_amount is not None and new_paid > 0:
                new_close_credit, new_close_due = calculate_carry_forward(new_total, new_paid)
            else:
                new_close_credit = int(base.get("closing_credit") or 0)
                new_close_due = int(base.get("closing_due") or 0)

            conn.execute(
                """
                INSERT INTO ledger_entries (
                    month_id, member_id, share, original_loan_amount, opening_loan_balance,
                    repaid_amount, closing_loan_balance, interest, fine, total_payable,
                    paid_amount, total_share, paid_status, payment_method, payment_date,
                    opening_credit, opening_due, closing_credit, closing_due, remark, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(month_id, member_id) DO UPDATE SET
                    share = excluded.share,
                    original_loan_amount = excluded.original_loan_amount,
                    opening_loan_balance = excluded.opening_loan_balance,
                    repaid_amount = excluded.repaid_amount,
                    closing_loan_balance = excluded.closing_loan_balance,
                    interest = excluded.interest,
                    fine = excluded.fine,
                    total_payable = excluded.total_payable,
                    paid_amount = excluded.paid_amount,
                    total_share = excluded.total_share,
                    paid_status = excluded.paid_status,
                    payment_method = excluded.payment_method,
                    payment_date = excluded.payment_date,
                    opening_credit = excluded.opening_credit,
                    opening_due = excluded.opening_due,
                    closing_credit = excluded.closing_credit,
                    closing_due = excluded.closing_due,
                    remark = excluded.remark,
                    updated_at = excluded.updated_at
                """,
                (
                    month_id,
                    member_id,
                    new_share,
                    new_orig,
                    new_open,
                    new_repaid,
                    new_closing,
                    new_interest,
                    new_fine,
                    new_total,
                    new_paid,
                    new_total_share,
                    new_status,
                    new_method,
                    new_pay_date,
                    new_open_credit,
                    new_open_due,
                    new_close_credit,
                    new_close_due,
                    new_remark,
                    utc_now(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM ledger_entries WHERE month_id = ? AND member_id = ?",
                (month_id, member_id),
            ).fetchone()
            entry = dict(row)
            if new_status == "PAID" and not entry.get("receipt_no"):
                year = int(month_row["year"]) if month_row else 0
                month = int(month_row["month"]) if month_row else 0
                receipt_no = f"RCT-{year}{month:02d}-{int(entry['id']):06d}"
                conn.execute(
                    "UPDATE ledger_entries SET receipt_no = ? WHERE id = ?",
                    (receipt_no, entry["id"]),
                )
                entry["receipt_no"] = receipt_no

            audit_fields = (
                "share", "repaid_amount", "interest", "fine", "total_payable",
                "paid_amount", "paid_status", "payment_method", "payment_date",
                "closing_loan_balance", "closing_credit", "closing_due", "receipt_no",
            )
            old_value = (
                {key: existing[key] for key in audit_fields if key in existing.keys()}
                if existing
                else None
            )
            new_value = {key: entry[key] for key in audit_fields}
            if old_value != new_value:
                member = conn.execute("SELECT name FROM members WHERE id = ?", (member_id,)).fetchone()
                self._record_audit(
                    conn,
                    actor,
                    "payment",
                    entry["id"],
                    member["name"] if member else str(member_id),
                    "created" if old_value is None else "updated",
                    old_value,
                    new_value,
                )
            return entry

    def get_month_sheet(self, month_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            month_row = conn.execute("SELECT * FROM months WHERE id = ?", (month_id,)).fetchone()
            if not month_row:
                return None
            month = dict(month_row)
            rows = conn.execute(
                """
                SELECT
                    mb.id AS member_id,
                    mb.sr_no,
                    mb.name,
                    mb.phone,
                    mb.active,
                    e.id AS entry_id,
                    COALESCE(e.share, 0) AS share,
                    COALESCE(e.original_loan_amount, 0) AS original_loan_amount,
                    COALESCE(e.opening_loan_balance, 0) AS opening_loan_balance,
                    COALESCE(e.repaid_amount, 0) AS repaid_amount,
                    COALESCE(e.closing_loan_balance, 0) AS closing_loan_balance,
                    COALESCE(e.interest, 0) AS interest,
                    COALESCE(e.fine, 0) AS fine,
                    COALESCE(e.total_payable, 0) AS total_payable,
                    COALESCE(e.paid_amount, 0) AS paid_amount,
                    COALESCE(e.total_share, 0) AS total_share,
                    COALESCE(e.paid_status, 'PENDING') AS paid_status,
                    COALESCE(e.payment_method, '') AS payment_method,
                    COALESCE(e.payment_date, '') AS payment_date,
                    COALESCE(e.opening_credit, 0) AS opening_credit,
                    COALESCE(e.opening_due, 0) AS opening_due,
                    COALESCE(e.closing_credit, 0) AS closing_credit,
                    COALESCE(e.closing_due, 0) AS closing_due,
                    COALESCE(e.receipt_no, '') AS receipt_no,
                    COALESCE(e.remark, '') AS remark
                FROM members mb
                LEFT JOIN ledger_entries e
                    ON e.member_id = mb.id AND e.month_id = ?
                WHERE mb.active = 1
                ORDER BY mb.sr_no, mb.id
                """,
                (month_id,),
            ).fetchall()
            entries = []
            for row in rows:
                entry = dict(row)
                if (
                    entry["paid_status"] == "PAID"
                    and not entry["receipt_no"]
                    and entry["entry_id"] is not None
                ):
                    receipt_no = (
                        f"RCT-{month['year']}{month['month']:02d}-{int(entry['entry_id']):06d}"
                    )
                    conn.execute(
                        """
                        UPDATE ledger_entries SET receipt_no = ?
                        WHERE id = ? AND COALESCE(receipt_no, '') = ''
                        """,
                        (receipt_no, entry["entry_id"]),
                    )
                    entry["receipt_no"] = receipt_no
                entries.append(entry)

            loans = conn.execute(
                """
                SELECT l.*, mb.name AS member_name, mb.sr_no AS sr_no
                FROM loans l
                JOIN members mb ON mb.id = l.member_id
                WHERE l.month_id = ?
                ORDER BY mb.sr_no, l.id
                """,
                (month_id,),
            ).fetchall()
            loan_list = [dict(l) for l in loans]

        disbursed_total = sum(
            int(l["amount"]) for l in loan_list if l["status"] in ("APPROVED", "DISBURSED")
        )
        summary = calculate_month_summary(
            entries,
            opening_cash=month["opening_cash"],
            extra_adjustment=month["extra_adjustment"],
            loans_disbursed=disbursed_total,
        )
        settings = self.get_settings()
        rollover_carry = calculate_rollover_carry_forward(
            entries,
            int(month["year"]),
            int(month["month"]),
            int(settings.get("due_day", "20")),
            float(settings.get("fine_per_day", "10")),
        )
        return {
            "month": month,
            "settings": settings,
            "entries": entries,
            "loans": loan_list,
            "summary": summary,
            "rollover_preview": {
                "pending_member_count": rollover_carry["pending_member_count"],
                "total_due": rollover_carry["total_due"],
            },
        }
