from __future__ import annotations

from typing import Any, Optional

from society_ledger.db_common import utc_now

class MemberMethods:

    def list_members(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            members = [
                dict(r) for r in conn.execute("SELECT * FROM members ORDER BY sr_no, id").fetchall()
            ]
            # Enrich each member with latest share/loan balances and lifetime totals
            for mb in members:
                mid = mb["id"]
                latest = conn.execute(
                    """
                    SELECT e.total_share, e.original_loan_amount, e.closing_loan_balance,
                           e.closing_credit, e.closing_due, e.paid_status,
                           m.year AS latest_year, m.month AS latest_month
                    FROM ledger_entries e
                    JOIN months m ON m.id = e.month_id
                    WHERE e.member_id = ?
                    ORDER BY m.year DESC, m.month DESC
                    LIMIT 1
                    """,
                    (mid,),
                ).fetchone()
                agg = conn.execute(
                    """
                    SELECT
                        COALESCE(SUM(CASE WHEN paid_status = 'PAID' THEN interest ELSE 0 END), 0) AS total_interest_paid,
                        COALESCE(SUM(CASE WHEN paid_status = 'PAID' THEN fine ELSE 0 END), 0) AS total_fine_paid,
                        COALESCE(SUM(CASE WHEN paid_status = 'PAID' THEN 1 ELSE 0 END), 0) AS months_paid,
                        COUNT(*) AS months_recorded
                    FROM ledger_entries
                    WHERE member_id = ?
                    """,
                    (mid,),
                ).fetchone()
                loan_count = conn.execute(
                    "SELECT COUNT(*) AS c FROM loans WHERE member_id = ? AND status IN ('APPROVED','DISBURSED')",
                    (mid,),
                ).fetchone()["c"]

                mb["total_share"] = int(latest["total_share"]) if latest else 0
                mb["original_loan_amount"] = int(latest["original_loan_amount"]) if latest else 0
                mb["current_loan_balance"] = int(latest["closing_loan_balance"]) if latest else 0
                mb["closing_credit"] = int(latest["closing_credit"]) if latest else 0
                mb["closing_due"] = int(latest["closing_due"]) if latest else 0
                mb["latest_status"] = latest["paid_status"] if latest else "NEW"
                mb["total_interest_paid"] = int(agg["total_interest_paid"]) if agg else 0
                mb["total_fine_paid"] = int(agg["total_fine_paid"]) if agg else 0
                mb["months_paid"] = int(agg["months_paid"]) if agg else 0
                mb["months_recorded"] = int(agg["months_recorded"]) if agg else 0
                mb["loans_taken"] = int(loan_count)
            return members

    def add_member(
        self, name: str, phone: str = "", sr_no: Optional[int] = None, notes: str = ""
    ) -> dict[str, Any]:
        settings = self.get_settings()
        max_members = int(settings.get("max_members", "0") or 0)
        with self._connect() as conn:
            if max_members > 0:
                active_count = conn.execute(
                    "SELECT COUNT(*) AS c FROM members WHERE active = 1"
                ).fetchone()["c"]
                if int(active_count) >= max_members:
                    raise ValueError(
                        f"Member limit reached ({active_count}/{max_members}). Increase Max Members in Settings to add more."
                    )
            if sr_no is None:
                max_sr = conn.execute("SELECT COALESCE(MAX(sr_no), 0) AS m FROM members").fetchone()["m"]
                sr_no = int(max_sr) + 1
            cur = conn.execute(
                "INSERT INTO members (sr_no, name, phone, notes, created_at) VALUES (?, ?, ?, ?, ?)",
                (sr_no, name.strip(), phone.strip(), notes.strip(), utc_now()),
            )
            member_id = cur.lastrowid
            row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
            return dict(row)

    def update_member(self, member_id: int, updates: dict[str, Any]) -> Optional[dict[str, Any]]:
        fields = []
        params = []
        for col in ("sr_no", "name", "phone", "active", "notes"):
            if col in updates:
                fields.append(f"{col} = ?")
                params.append(updates[col])
        if not fields:
            return self.get_member(member_id)
        params.append(member_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE members SET {', '.join(fields)} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
            return dict(row) if row else None

    def get_member(self, member_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
            return dict(row) if row else None

    def get_member_history(self, member_id: int) -> dict[str, Any]:
        member = self.get_member(member_id)
        if not member:
            return {}
        with self._connect() as conn:
            entries = conn.execute(
                """
                SELECT e.*, m.year, m.month, m.meeting_date
                FROM ledger_entries e
                JOIN months m ON m.id = e.month_id
                WHERE e.member_id = ?
                ORDER BY m.year DESC, m.month DESC
                """,
                (member_id,),
            ).fetchall()
            loans = conn.execute(
                """
                SELECT l.*, m.year, m.month
                FROM loans l
                JOIN months m ON m.id = l.month_id
                WHERE l.member_id = ?
                ORDER BY l.id DESC
                """,
                (member_id,),
            ).fetchall()
            return {
                "member": member,
                "entries": [dict(r) for r in entries],
                "loans": [dict(r) for r in loans],
            }
