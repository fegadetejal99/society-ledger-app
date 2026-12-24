"""Month creation, rollover, and lifecycle repository methods."""

from __future__ import annotations

from typing import Any, Optional

from society_ledger.calculator import calculate_next_opening_balance
from society_ledger.db_common import utc_now


class MonthMethods:
    def list_months(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM months ORDER BY year DESC, month DESC").fetchall()
            return [dict(r) for r in rows]

    def get_previous_closing_cash(self, year: int, month: int) -> tuple[int, Optional[dict[str, Any]]]:
        """Return (closing_cash, previous_month_dict) for the most recent month before (year, month)."""
        with self._connect() as conn:
            prev = conn.execute(
                """
                SELECT * FROM months
                WHERE (year < ?) OR (year = ? AND month < ?)
                ORDER BY year DESC, month DESC
                LIMIT 1
                """,
                (year, year, month),
            ).fetchone()
        if not prev:
            return 0, None
        sheet = self.get_month_sheet(prev["id"])
        if not sheet:
            return 0, dict(prev)
        if prev["actual_closing_cash"] is not None and prev["actual_closing_bank"] is not None:
            return int(prev["actual_closing_cash"]) + int(prev["actual_closing_bank"]), dict(prev)
        return int(sheet["summary"]["closing_cash"]), dict(prev)

    def create_month(
        self,
        year: int,
        month: int,
        opening_cash: Optional[int] = None,
        meeting_date: str = "21",
        extra_adjustment: int = 0,
        extra_note: str = "",
    ) -> dict[str, Any]:
        if opening_cash is None:
            opening_cash, _ = self.get_previous_closing_cash(year, month)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO months (year, month, meeting_date, opening_cash, extra_adjustment, extra_note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (year, month, str(meeting_date), int(opening_cash), int(extra_adjustment), extra_note, utc_now()),
            )
            month_id = cur.lastrowid
            row = conn.execute("SELECT * FROM months WHERE id = ?", (month_id,)).fetchone()
            return dict(row)

    def update_month(self, month_id: int, updates: dict[str, Any]) -> Optional[dict[str, Any]]:
        fields = []
        params = []
        for col in (
            "meeting_date",
            "opening_cash",
            "extra_adjustment",
            "extra_note",
            "actual_closing_cash",
            "actual_closing_bank",
            "reconciliation_note",
            "status",
        ):
            if col in updates:
                value = updates[col]
                if col in ("actual_closing_cash", "actual_closing_bank"):
                    if value is not None and int(value) < 0:
                        raise ValueError(f"{col.replace('_', ' ').capitalize()} cannot be negative.")
                    value = None if value in ("", None) else int(value)
                if col == "status" and value not in ("OPEN", "CLOSED"):
                    raise ValueError("Month status must be OPEN or CLOSED.")
                fields.append(f"{col} = ?")
                params.append(value)
        if "actual_closing_cash" in updates or "actual_closing_bank" in updates:
            fields.append("reconciled_at = ?")
            params.append(utc_now())
        if fields:
            params.append(month_id)
            with self._connect() as conn:
                conn.execute(f"UPDATE months SET {', '.join(fields)} WHERE id = ?", params)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM months WHERE id = ?", (month_id,)).fetchone()
            return dict(row) if row else None

    def rollover_to_next_month(
        self,
        source_month_id: int,
        year: Optional[int] = None,
        month: Optional[int] = None,
    ) -> dict[str, Any]:
        """Close the current month and create a later month carrying balances forward."""
        sheet = self.get_month_sheet(source_month_id)
        if not sheet:
            raise ValueError("Source month not found.")

        src = sheet["month"]
        if src["status"] == "CLOSED":
            raise ValueError("This month is already closed and cannot be rolled over again.")

        default_year = src["year"] + 1 if src["month"] == 12 else src["year"]
        default_month = 1 if src["month"] == 12 else src["month"] + 1
        if year is None and month is None:
            target_year, target_month = default_year, default_month
        elif year is None or month is None:
            raise ValueError("Both the new month and year are required.")
        else:
            target_year, target_month = int(year), int(month)

        if target_year < 1 or target_year > 9999 or target_month < 1 or target_month > 12:
            raise ValueError("Choose a valid month and year.")
        if target_year * 12 + target_month <= int(src["year"]) * 12 + int(src["month"]):
            raise ValueError("Choose a month after the month being closed.")

        settings = sheet["settings"]
        default_share = int(settings.get("monthly_share", "1000"))

        new_loans_by_member: dict[int, int] = {}
        for loan in sheet["loans"]:
            if loan["status"] in ("APPROVED", "DISBURSED"):
                mid = int(loan["member_id"])
                new_loans_by_member[mid] = new_loans_by_member.get(mid, 0) + int(loan["amount"])

        next_month = self.create_month(
            year=target_year,
            month=target_month,
            opening_cash=(
                int(src["actual_closing_cash"]) + int(src["actual_closing_bank"])
                if src["actual_closing_cash"] is not None and src["actual_closing_bank"] is not None
                else sheet["summary"]["closing_cash"]
            ),
            meeting_date=src["meeting_date"],
        )

        for entry in sheet["entries"]:
            member_id = int(entry["member_id"])
            added_loan = new_loans_by_member.get(member_id, 0)
            opening_bal = calculate_next_opening_balance(entry["closing_loan_balance"], added_loan)
            orig_loan = (
                int(entry["original_loan_amount"]) + added_loan
                if added_loan > 0
                else (int(entry["original_loan_amount"]) if opening_bal > 0 else 0)
            )
            cum_share = int(entry["total_share"]) + default_share
            self.upsert_entry(
                month_id=next_month["id"],
                member_id=member_id,
                share=default_share,
                original_loan_amount=orig_loan,
                opening_loan_balance=opening_bal,
                repaid_amount=0,
                fine=0,
                opening_credit=int(entry.get("closing_credit") or 0),
                opening_due=int(entry.get("closing_due") or 0),
                total_share=cum_share,
                paid_status="PENDING",
                remark=f"New loan ₹{added_loan:,}" if added_loan > 0 else "",
                auto_calc=True,
            )

        self.update_month(source_month_id, {"status": "CLOSED"})
        sheet_out = self.get_month_sheet(next_month["id"])  # type: ignore[assignment]
        return sheet_out
