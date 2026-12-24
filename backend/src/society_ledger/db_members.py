from __future__ import annotations

from typing import Any, Optional

from society_ledger.db_common import utc_now

class MemberMethods:

    def list_members(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        with self._connect() as conn:
            sql = "SELECT * FROM members ORDER BY sr_no, id" if include_inactive else "SELECT * FROM members WHERE active = 1 ORDER BY sr_no, id"
            members = [dict(r) for r in conn.execute(sql).fetchall()]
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

    def update_member(
        self,
        member_id: int,
        updates: dict[str, Any],
        actor: str = "Local operator",
    ) -> Optional[dict[str, Any]]:
        before = self.get_member(member_id)
        if not before:
            return None
        cleaned: dict[str, Any] = {}
        for col in ("sr_no", "name", "phone", "active", "notes"):
            if col not in updates:
                continue
            val = updates[col]
            if col == "name":
                text = str(val or "").strip()
                if not text:
                    raise ValueError("Member name is required.")
                cleaned[col] = text
            elif col == "phone":
                cleaned[col] = str(val or "").strip()
            elif col == "notes":
                cleaned[col] = str(val or "").strip()
            elif col == "sr_no":
                num = int(val)
                if num < 1:
                    raise ValueError("Sr number must be at least 1.")
                cleaned[col] = num
            elif col == "active":
                cleaned[col] = 1 if val else 0
        if not cleaned:
            return before
        fields = [f"{col} = ?" for col in cleaned]
        params = list(cleaned.values()) + [member_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE members SET {', '.join(fields)} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
            after = dict(row) if row else None
            if after:
                self._record_audit(
                    conn,
                    actor=actor,
                    entity_type="member",
                    entity_id=member_id,
                    entity_label=f"{after['sr_no']}. {after['name']}",
                    action="updated",
                    old_value={k: before.get(k) for k in cleaned},
                    new_value={k: after.get(k) for k in cleaned},
                )
            return after

    def get_member_settlement(self, member_id: int) -> dict[str, Any]:
        """Calculate a departing member's share refund, pending dues, and net settlement."""
        member = self.get_member(member_id)
        if not member:
            return {}
        with self._connect() as conn:
            latest = conn.execute(
                """
                SELECT e.*, m.year, m.month, m.status AS month_status, m.id AS month_row_id
                FROM ledger_entries e
                JOIN months m ON m.id = e.month_id
                WHERE e.member_id = ?
                ORDER BY m.year DESC, m.month DESC
                LIMIT 1
                """,
                (member_id,),
            ).fetchone()
            open_month = conn.execute(
                "SELECT id, year, month FROM months WHERE status = 'OPEN' ORDER BY year DESC, month DESC LIMIT 1"
            ).fetchone()

        share_refund = int(latest["total_share"]) if latest else 0
        advance_credit = int(latest["closing_credit"]) if latest else 0
        loan_balance = int(latest["closing_loan_balance"]) if latest else 0
        shortfall_due = int(latest["closing_due"]) if latest else 0

        pending_interest_fine = 0
        if latest and latest["paid_status"] != "PAID":
            pending_interest_fine = int(latest["interest"] or 0) + int(latest["fine"] or 0)

        gross_refund = share_refund + advance_credit
        total_deductions = loan_balance + pending_interest_fine + shortfall_due
        net_payout = gross_refund - total_deductions

        if net_payout > 0:
            direction = "society_pays_member"
        elif net_payout < 0:
            direction = "member_pays_society"
        else:
            direction = "even"

        return {
            "member": member,
            "has_ledger_history": latest is not None,
            "latest_period": (
                {"month_id": latest["month_row_id"], "year": latest["year"], "month": latest["month"], "status": latest["month_status"]}
                if latest else None
            ),
            "open_month": dict(open_month) if open_month else None,
            "share_refund": share_refund,
            "advance_credit": advance_credit,
            "loan_balance": loan_balance,
            "pending_interest_fine": pending_interest_fine,
            "shortfall_due": shortfall_due,
            "gross_refund": gross_refund,
            "total_deductions": total_deductions,
            "net_payout": net_payout,
            "direction": direction,
        }

    def settle_and_delete_member(
        self,
        member_id: int,
        actor: str = "Local operator",
        note: str = "",
    ) -> Optional[dict[str, Any]]:
        """Settle a member's shares and pending dues/loans, adjust open-month cash, and deactivate them."""
        settlement = self.get_member_settlement(member_id)
        if not settlement:
            return None
        member = settlement["member"]
        if not member.get("active", 1):
            raise ValueError("Member is already exited/inactive.")

        clean_note = note.strip()
        net_payout = int(settlement["net_payout"])
        tag = f"Settled & Exited ({clean_note})" if clean_note else "Settled & Exited"

        with self._connect() as conn:
            # Close out the latest open month entry if one exists
            open_month = settlement["open_month"]
            if open_month:
                om_id = int(open_month["id"])
                existing = conn.execute(
                    "SELECT * FROM ledger_entries WHERE month_id = ? AND member_id = ?",
                    (om_id, member_id),
                ).fetchone()
                open_month_paid = 0
                if existing:
                    open_month_paid = int(existing["paid_amount"] or 0)
                    old_remark = str(existing["remark"] or "").strip()
                    new_remark = f"{old_remark} | {tag}".strip(" |") if old_remark else tag
                    conn.execute(
                        """
                        UPDATE ledger_entries
                        SET closing_loan_balance = 0,
                            closing_credit = 0,
                            closing_due = 0,
                            total_share = 0,
                            paid_status = 'PAID',
                            remark = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (new_remark, utc_now(), existing["id"]),
                    )
                # Once active=0, this member's open-month paid_amount leaves the sheet sum,
                # so roll (open_month_paid - net_payout) into extra_adjustment to keep cash exact.
                cash_delta = open_month_paid - net_payout
                if cash_delta != 0:
                    m_row = conn.execute(
                        "SELECT extra_adjustment, extra_note FROM months WHERE id = ?",
                        (om_id,),
                    ).fetchone()
                    new_adj = int(m_row["extra_adjustment"] or 0) + cash_delta
                    prev_note = str(m_row["extra_note"] or "").strip()
                    exit_note = f"{member['name']} exit settlement ({cash_delta:+d})"
                    combined_note = f"{prev_note}; {exit_note}".strip("; ") if prev_note else exit_note
                    conn.execute(
                        "UPDATE months SET extra_adjustment = ?, extra_note = ? WHERE id = ?",
                        (new_adj, combined_note, om_id),
                    )

            # Soft-deactivate member so historical sheets stay accurate while freeing their roster slot
            exit_notes = str(member.get("notes") or "").strip()
            combined_member_notes = f"{exit_notes} | {tag}".strip(" |") if exit_notes else tag
            conn.execute(
                "UPDATE members SET active = 0, notes = ? WHERE id = ?",
                (combined_member_notes, member_id),
            )

            self._record_audit(
                conn,
                actor=actor,
                entity_type="member",
                entity_id=member_id,
                entity_label=f"{member['sr_no']}. {member['name']}",
                action="settled_exit",
                old_value={
                    "active": 1,
                    "total_share": settlement["share_refund"],
                    "loan_balance": settlement["loan_balance"],
                    "pending_interest_fine": settlement["pending_interest_fine"],
                    "shortfall_due": settlement["shortfall_due"],
                    "advance_credit": settlement["advance_credit"],
                },
                new_value={
                    "active": 0,
                    "gross_refund": settlement["gross_refund"],
                    "total_deductions": settlement["total_deductions"],
                    "net_payout": net_payout,
                    "direction": settlement["direction"],
                    "note": clean_note,
                },
            )

        return {
            "deleted": True,
            "settlement": settlement,
            "note": clean_note,
        }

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
