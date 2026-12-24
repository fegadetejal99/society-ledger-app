"""Create, restore, and authentication HTTP routes."""

from __future__ import annotations

import base64
import secrets
import sqlite3
from urllib.parse import unquote

from society_ledger.spreadsheet import parse_members_spreadsheet


class PostRoutes:
    def do_POST(self) -> None:
        parts = self._route_parts()
        try:
            body = self._read_json()

            if parts == ["api", "import", "parse"]:
                filename = str(body.get("filename", "")).strip()
                encoded = str(body.get("content_base64", "")).strip()
                if not filename or not encoded:
                    self._send_json(400, {"error": "File name and content are required."})
                    return
                if len(encoded) > 8_000_000:
                    self._send_json(400, {"error": "File is too large (max ~5 MB)."})
                    return
                raw_bytes = base64.b64decode(encoded)
                parsed = parse_members_spreadsheet(filename, raw_bytes)
                self._send_json(200, parsed)
                return

            # Multi-society creation lives outside any single society scope
            if parts == ["api", "societies"]:
                created = self._registry.create_society(
                    name=str(body.get("name", "")),
                    name_local=str(body.get("name_local", "")),
                    currency=str(body.get("currency", "₹")),
                    locale=str(body.get("locale", "en-IN")),
                    monthly_share=int(body.get("monthly_share", 1000)),
                    monthly_interest_rate_pct=float(body.get("monthly_interest_rate_pct", 1.0)),
                    fine_per_day=int(body.get("fine_per_day", 10)),
                    due_day=int(body.get("due_day", 20)),
                    default_meeting_day=str(body.get("default_meeting_day", "21")),
                    max_members=int(body.get("max_members", 30)),
                    opening_cash=int(body.get("opening_cash", 0)),
                    start_year=int(body.get("start_year", 2026)),
                    start_month=int(body.get("start_month", 1)),
                )
                self._send_json(201, created)
                return

            sid, db = self._resolve_society()
            sessions = self._sessions(sid)

            # Auth endpoints are always reachable
            if parts == ["api", "auth", "unlock"]:
                pin = str(body.get("pin", ""))
                if not db.has_pin():
                    self._send_json(200, {"unlocked": True, "pin_enabled": False, "token": ""})
                    return
                if not db.verify_pin(pin):
                    self._send_json(401, {"error": "Invalid Treasurer PIN"})
                    return
                token = secrets.token_urlsafe(24)
                with self._sessions_lock:
                    sessions.add(token)
                self._send_json(200, {"unlocked": True, "pin_enabled": True, "token": token})
                return

            if parts == ["api", "auth", "lock"]:
                token = self.headers.get("X-Treasurer-Token", "")
                with self._sessions_lock:
                    sessions.discard(token)
                self._send_json(200, {"unlocked": not db.has_pin(), "pin_enabled": db.has_pin()})
                return

            if parts == ["api", "auth", "pin"]:
                if not self._require_treasurer(sid, db):
                    return
                new_pin = str(body.get("pin", "")).strip()
                if not new_pin and db.has_pin():
                    current_pin = str(body.get("current_pin", "")).strip()
                    if not current_pin or not db.verify_pin(current_pin):
                        self._send_json(401, {"error": "Invalid current Treasurer PIN"})
                        return
                db.set_pin(new_pin)
                with self._sessions_lock:
                    sessions.clear()
                new_token = ""
                if new_pin:
                    new_token = secrets.token_urlsafe(24)
                    with self._sessions_lock:
                        sessions.add(new_token)
                self._send_json(200, {"pin_enabled": bool(new_pin), "unlocked": True, "token": new_token})
                return

            if not self._require_treasurer(sid, db):
                return

            if parts == ["api", "members"]:
                name = str(body.get("name", "")).strip()
                if not name:
                    self._send_json(400, {"error": "Member name is required"})
                    return
                member = db.add_member(
                    name=name,
                    phone=str(body.get("phone", "")),
                    sr_no=int(body["sr_no"]) if body.get("sr_no") else None,
                    notes=str(body.get("notes", "")),
                )
                self._send_json(201, member)
                return

            if len(parts) == 4 and parts[:2] == ["api", "members"] and parts[3] == "settle-delete":
                result = db.settle_and_delete_member(
                    int(parts[2]),
                    actor=self._audit_actor(db),
                    note=str(body.get("note", "")),
                )
                if not result:
                    self._send_json(404, {"error": "Member not found"})
                    return
                self._send_json(200, result)
                return

            if parts == ["api", "months"]:
                raw_open = body.get("opening_cash")
                opening_cash = None if raw_open is None or raw_open == "" else int(raw_open)
                month = db.create_month(
                    year=int(body["year"]),
                    month=int(body["month"]),
                    opening_cash=opening_cash,
                    meeting_date=str(body.get("meeting_date", "21")),
                    extra_adjustment=int(body.get("extra_adjustment", 0)),
                    extra_note=str(body.get("extra_note", "")),
                )
                self._send_json(201, month)
                return

            if len(parts) == 4 and parts[:2] == ["api", "months"] and parts[3] == "rollover":
                raw_year = body.get("year")
                raw_month = body.get("month")
                next_sheet = db.rollover_to_next_month(
                    int(parts[2]),
                    year=int(raw_year) if raw_year not in (None, "") else None,
                    month=int(raw_month) if raw_month not in (None, "") else None,
                )
                self._send_json(201, next_sheet)
                return

            if len(parts) == 4 and parts[:2] == ["api", "months"] and parts[3] == "undo-rollover":
                restored_sheet = db.undo_rollover(
                    int(parts[2]), actor=self._audit_actor(db)
                )
                self._send_json(200, restored_sheet)
                return

            if len(parts) == 4 and parts[:2] == ["api", "months"] and parts[3] == "loans":
                loan = db.create_loan(
                    month_id=int(parts[2]),
                    member_id=int(body["member_id"]),
                    amount=int(body["amount"]),
                    term_months=int(body["term_months"]) if body.get("term_months") else 0,
                    purpose=str(body.get("purpose", "")),
                    status=str(body.get("status", "REQUESTED")),
                    approvals_count=int(body.get("approvals_count", 0)),
                    actor=self._audit_actor(db),
                )
                self._send_json(201, loan)
                return

            if parts == ["api", "backups"]:
                reason = str(body.get("reason", "manual"))
                self._send_json(201, db.create_backup(reason=reason))
                return

            if len(parts) == 4 and parts[:2] == ["api", "backups"] and parts[3] == "restore":
                try:
                    result = db.restore_backup(unquote(parts[2]))
                    self._send_json(200, result)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                except FileNotFoundError as exc:
                    self._send_json(404, {"error": str(exc)})
                return

            self._send_json(404, {"error": "Not found"})
        except sqlite3.IntegrityError as exc:
            self._send_json(409, {"error": f"Duplicate or invalid record: {exc}"})
        except Exception as exc:
            self._send_json(400, {"error": str(exc)})
