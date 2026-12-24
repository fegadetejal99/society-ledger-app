"""Update HTTP routes for settings, ledger entries, and records."""

from __future__ import annotations




class UpdateRoutes:
    def do_PUT(self) -> None:
        parts = self._route_parts()
        try:
            sid, db = self._resolve_society()
        except (ValueError, FileNotFoundError) as exc:
            self._send_json(404, {"error": str(exc)})
            return
        if not self._require_treasurer(sid, db):
            return
        try:
            body = self._read_json()

            if parts == ["api", "settings"]:
                self._send_json(200, db.update_settings(body))
                return

            if len(parts) == 5 and parts[:2] == ["api", "months"] and parts[3] == "entries":
                entry = db.upsert_entry(
                    month_id=int(parts[2]),
                    member_id=int(parts[4]),
                    share=body.get("share"),
                    original_loan_amount=body.get("original_loan_amount"),
                    opening_loan_balance=body.get("opening_loan_balance"),
                    repaid_amount=body.get("repaid_amount"),
                    interest=body.get("interest"),
                    fine=body.get("fine"),
                    paid_amount=body.get("paid_amount"),
                    total_share=body.get("total_share"),
                    paid_status=body.get("paid_status"),
                    payment_method=body.get("payment_method"),
                    payment_date=body.get("payment_date"),
                    opening_credit=body.get("opening_credit"),
                    opening_due=body.get("opening_due"),
                    closing_credit=body.get("closing_credit"),
                    closing_due=body.get("closing_due"),
                    remark=body.get("remark"),
                    auto_calc=bool(body.get("auto_calc", True)),
                    actor=self._audit_actor(db),
                )
                self._send_json(200, entry)
                return

            self._send_json(404, {"error": "Not found"})
        except Exception as exc:
            self._send_json(400, {"error": str(exc)})

    def do_PATCH(self) -> None:
        parts = self._route_parts()
        try:
            sid, db = self._resolve_society()
        except (ValueError, FileNotFoundError) as exc:
            self._send_json(404, {"error": str(exc)})
            return
        if not self._require_treasurer(sid, db):
            return
        try:
            body = self._read_json()

            if len(parts) == 3 and parts[:2] == ["api", "members"]:
                updated = db.update_member(int(parts[2]), body, actor=self._audit_actor(db))
                self._send_json(200 if updated else 404, updated or {"error": "Not found"})
                return

            if len(parts) == 3 and parts[:2] == ["api", "months"]:
                updated = db.update_month(int(parts[2]), body)
                self._send_json(200 if updated else 404, updated or {"error": "Not found"})
                return

            if len(parts) == 3 and parts[:2] == ["api", "loans"]:
                updated = db.update_loan(int(parts[2]), body, actor=self._audit_actor(db))
                self._send_json(200 if updated else 404, updated or {"error": "Not found"})
                return

            self._send_json(404, {"error": "Not found"})
        except Exception as exc:
            self._send_json(400, {"error": str(exc)})
