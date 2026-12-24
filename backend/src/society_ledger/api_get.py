"""Read-only HTTP routes for app data, reports, and backups."""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from urllib.parse import parse_qs, unquote, urlparse

from society_ledger.exports import (
    build_all_csv_export,
    build_all_reports_html,
    build_csv_export,
    build_report_html,
)
from society_ledger.reports import build_member_passbook_html, build_member_statement_html
from society_ledger.spreadsheet import XLSX_CONTENT_TYPE, build_all_xlsx, build_month_xlsx
from society_ledger.upi import build_upi_uri, render_qr_svg, validate_upi_id
from society_ledger.whatsapp import MONTH_NAMES_EN, build_whatsapp_messages
from society_ledger.whatsapp_locales import default_whatsapp_locales


class GetRoutes:
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        parts = self._route_parts()

        if path == "/api/societies":
            self._send_json(200, self._registry.list_societies())
            return

        if path == "/api/locales/whatsapp":
            self._send_json(200, default_whatsapp_locales.list_languages())
            return

        try:
            sid, db = self._resolve_society()
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        except FileNotFoundError as exc:
            self._send_json(404, {"error": str(exc)})
            return

        if path == "/":
            self._send_json(
                200,
                {
                    "service": "society-ledger-backend",
                    "status": "ok",
                    "endpoints": [
                        "/api/health",
                        "/api/societies",
                        "/api/settings",
                        "/api/auth/status",
                        "/api/audit",
                        "/api/members",
                        "/api/members/<member_id>/loan-schedule",
                        "/api/loans/history",
                        "/api/months",
                        "/api/backups",
                        "/api/export/all.csv",
                        "/report/<month_id>",
                        "/report/member/<member_id>",
                        "/report/all",
                    ],
                },
            )
            return

        if len(parts) == 2 and parts[0] == "report":
            query = parse_qs(parsed.query)
            auto_print = query.get("print", ["0"])[0] == "1"
            if parts[1] == "all":
                self._send_text(200, build_all_reports_html(db, auto_print=auto_print, society_id=sid), "text/html; charset=utf-8")
                return
            sheet = db.get_month_sheet(int(parts[1]))
            if not sheet:
                self._send_text(404, "<h1>Report not found</h1>", "text/html; charset=utf-8")
                return
            self._send_text(200, build_report_html(sheet, auto_print=auto_print, society_id=sid), "text/html; charset=utf-8")
            return

        if len(parts) == 2 and parts[0] == "passbook":
            query = parse_qs(parsed.query)
            auto_print = query.get("print", ["0"])[0] == "1"
            history = db.get_member_history(int(parts[1]))
            if not history:
                self._send_text(404, "<h1>Member not found</h1>", "text/html; charset=utf-8")
                return
            self._send_text(
                200,
                build_member_passbook_html(
                    history,
                    db.get_settings(),
                    society_id=sid,
                    auto_print=auto_print,
                ),
                "text/html; charset=utf-8",
            )
            return

        if len(parts) == 3 and parts[:2] == ["report", "member"]:
            query = parse_qs(parsed.query)
            try:
                history = db.get_member_history(int(parts[2]))
                if not history:
                    self._send_json(404, {"error": "Member not found"})
                    return

                def parse_period(value: str) -> Optional[tuple[int, int]]:
                    if not value:
                        return None
                    parsed_period = datetime.strptime(value, "%Y-%m")
                    return parsed_period.year, parsed_period.month

                start = parse_period(query.get("from", [""])[0])
                end = parse_period(query.get("to", [""])[0])
                if start and end and start > end:
                    raise ValueError("The starting month must be before the ending month.")
                history["entries"] = [
                    entry for entry in history["entries"]
                    if (start is None or (entry["year"], entry["month"]) >= start)
                    and (end is None or (entry["year"], entry["month"]) <= end)
                ]
                history["loans"] = [
                    loan for loan in history["loans"]
                    if (start is None or (loan["year"], loan["month"]) >= start)
                    and (end is None or (loan["year"], loan["month"]) <= end)
                ]
                if start and end:
                    period_label = f"{start[0]}-{start[1]:02d} to {end[0]}-{end[1]:02d}"
                elif start:
                    period_label = f"From {start[0]}-{start[1]:02d}"
                elif end:
                    period_label = f"Through {end[0]}-{end[1]:02d}"
                else:
                    period_label = "All available months"
                self._send_text(
                    200,
                    build_member_statement_html(
                        history,
                        db.get_settings(),
                        period_label=period_label,
                        auto_print=query.get("print", ["0"])[0] == "1",
                    ),
                    "text/html; charset=utf-8",
                )
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if path == "/api/export/all.xlsx":
            raw = build_all_xlsx(db, MONTH_NAMES_EN)
            self.send_response(200)
            self.send_header("Content-Type", XLSX_CONTENT_TYPE)
            self._send_cors_headers()
            self.send_header("Content-Disposition", 'attachment; filename="society-ledger-all-months.xlsx"')
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if path == "/api/export/all.csv":
            self._send_text(
                200,
                build_all_csv_export(db),
                "text/csv; charset=utf-8",
                filename="society-ledger-all-months.csv",
            )
            return

        if path == "/api/health":
            self._send_json(200, {"status": "ok", "society": sid, "db": str(db.db_path)})
            return

        if path == "/api/auth/status":
            pin_enabled = db.has_pin()
            self._send_json(200, {"pin_enabled": pin_enabled, "unlocked": self._is_unlocked(sid, db)})
            return

        if path == "/api/upi/qr.svg":
            query = parse_qs(parsed.query)
            settings = dict(db.get_settings())
            try:
                if "upi_id" in query:
                    override_id = validate_upi_id(query["upi_id"][0])
                    settings["upi_id"] = override_id
                    settings["upi_enabled"] = "1" if override_id else "0"
                if "payee" in query:
                    settings["upi_payee_name"] = query["payee"][0].strip()[:80]
                if "note_prefix" in query:
                    settings["upi_note_prefix"] = query["note_prefix"][0].strip()[:40]
                if "include_amount" in query:
                    val = query["include_amount"][0].strip().lower()
                    settings["upi_include_amount"] = "0" if val in ("0", "false", "no", "off") else "1"
                raw_amt = query.get("amount", [""])[0].strip()
                amount = float(raw_amt) if raw_amt else None
                if amount is not None and amount < 0:
                    raise ValueError("Amount cannot be negative.")
                note = query.get("note", [""])[0]
                ref = query.get("ref", [""])[0]
                size = max(100, min(420, int(query.get("size", ["180"])[0] or 180)))
                uri = build_upi_uri(settings, amount=amount, note=note, ref=ref)
                if not uri:
                    self._send_json(400, {"error": "UPI ID is not configured or UPI is disabled."})
                    return
                svg = render_qr_svg(uri, size=size)
                raw = svg.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self._send_cors_headers()
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if path == "/api/settings":
            self._send_json(200, db.get_settings())
            return

        if path == "/api/members":
            self._send_json(200, db.list_members())
            return

        if path == "/api/loans/history":
            self._send_json(200, db.get_loan_history())
            return

        if path == "/api/audit":
            query = parse_qs(parsed.query)
            try:
                limit = int(query.get("limit", ["200"])[0])
            except ValueError:
                self._send_json(400, {"error": "Audit limit must be a whole number."})
                return
            self._send_json(200, db.list_audit_events(limit))
            return

        if len(parts) == 4 and parts[:2] == ["api", "members"] and parts[3] == "history":
            history = db.get_member_history(int(parts[2]))
            if not history:
                self._send_json(404, {"error": "Member not found"})
                return
            self._send_json(200, history)
            return

        if len(parts) == 4 and parts[:2] == ["api", "members"] and parts[3] == "loan-schedule":
            schedule = db.get_member_loan_schedule(int(parts[2]))
            if not schedule:
                self._send_json(404, {"error": "Member not found"})
                return
            self._send_json(200, schedule)
            return

        if len(parts) == 4 and parts[:2] == ["api", "members"] and parts[3] == "settlement":
            settlement = db.get_member_settlement(int(parts[2]))
            if not settlement:
                self._send_json(404, {"error": "Member not found"})
                return
            self._send_json(200, settlement)
            return

        if path == "/api/months/next-defaults":
            all_months = db.list_months()
            settings = db.get_settings()
            meeting_day = settings.get("default_meeting_day", "21")
            today = datetime.now()
            if not all_months:
                self._send_json(200, {
                    "year": today.year, "month": today.month, "opening_cash": 0,
                    "meeting_date": meeting_day, "source": None,
                })
                return
            latest = all_months[0]
            ny = latest["year"] + 1 if latest["month"] == 12 else latest["year"]
            nm = 1 if latest["month"] == 12 else latest["month"] + 1
            if ny * 12 + nm < today.year * 12 + today.month:
                ny, nm = today.year, today.month
            prev_sheet = db.get_month_sheet(latest["id"])
            if (
                latest.get("actual_closing_cash") is not None
                and latest.get("actual_closing_bank") is not None
            ):
                closing = int(latest["actual_closing_cash"]) + int(latest["actual_closing_bank"])
            else:
                closing = int(prev_sheet["summary"]["closing_cash"]) if prev_sheet else 0
            self._send_json(200, {
                "year": ny,
                "month": nm,
                "opening_cash": closing,
                "meeting_date": meeting_day,
                "source": f"{MONTH_NAMES_EN[latest['month']]} {latest['year']}",
            })
            return

        if path == "/api/months":
            self._send_json(200, db.list_months())
            return

        if len(parts) == 3 and parts[:2] == ["api", "months"]:
            sheet = db.get_month_sheet(int(parts[2]))
            if not sheet:
                self._send_json(404, {"error": "Month not found"})
                return
            sheet["can_undo_rollover"] = db.can_undo_rollover(int(parts[2]))
            self._send_json(200, sheet)
            return

        if len(parts) == 4 and parts[:2] == ["api", "months"] and parts[3] == "export.xlsx":
            sheet = db.get_month_sheet(int(parts[2]))
            if not sheet:
                self._send_json(404, {"error": "Month not found"})
                return
            m = sheet["month"]
            raw = build_month_xlsx(sheet)
            self.send_response(200)
            self.send_header("Content-Type", XLSX_CONTENT_TYPE)
            self._send_cors_headers()
            self.send_header("Content-Disposition", f'attachment; filename="society-ledger-{m["year"]}-{m["month"]:02d}.xlsx"')
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if len(parts) == 4 and parts[:2] == ["api", "months"] and parts[3] == "export":
            sheet = db.get_month_sheet(int(parts[2]))
            if not sheet:
                self._send_json(404, {"error": "Month not found"})
                return
            m = sheet["month"]
            fname = f"society-ledger-{m['year']}-{m['month']:02d}.csv"
            self._send_text(200, build_csv_export(sheet), "text/csv; charset=utf-8", filename=fname)
            return

        if len(parts) == 4 and parts[:2] == ["api", "months"] and parts[3] == "whatsapp":
            sheet = db.get_month_sheet(int(parts[2]))
            if not sheet:
                self._send_json(404, {"error": "Month not found"})
                return
            self._send_json(200, build_whatsapp_messages(sheet))
            return

        if path == "/api/backup":
            raw = db.db_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self._send_cors_headers()
            self.send_header("Content-Disposition", 'attachment; filename="society-backup.db"')
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if path == "/api/backups":
            self._send_json(200, db.list_backups())
            return

        if len(parts) == 4 and parts[:2] == ["api", "backups"] and parts[3] == "download":
            try:
                snap = db.get_backup_file(unquote(parts[2]))
                raw = snap.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self._send_cors_headers()
                self.send_header("Content-Disposition", f'attachment; filename="{snap.name}"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except FileNotFoundError as exc:
                self._send_json(404, {"error": str(exc)})
            return

        _ = parse_qs(parsed.query)
        self._send_json(404, {"error": "Not found"})
