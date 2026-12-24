import json
import threading
import urllib.request

from society_ledger.db import SocietyDB
from society_ledger.server import _build_member_whatsapp_text, create_server


def _req(url: str, method: str = "GET", payload=None, headers=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {"Content-Type": "application/json"} if payload is not None else {}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req) as resp:
        return resp.status, resp.read().decode("utf-8")


def test_paid_member_message_still_prompts_for_outstanding_loan():
    entry = {
        "name": "Test Member",
        "paid_status": "PAID",
        "paid_amount": 1000,
        "total_payable": 1000,
        "closing_loan_balance": 5000,
        "repaid_amount": 0,
    }
    month = {"month": 12, "year": 2025}
    settings = {"society_name": "Test Society", "currency": "₹", "due_day": "20"}

    text = _build_member_whatsapp_text(entry, month, settings, lang="en")

    assert "Remaining Loan: ₹5,000" in text
    assert "agreed loan repayment" in text
    entry["closing_loan_balance"] = 0
    no_loan_text = _build_member_whatsapp_text(entry, month, settings, lang="en")
    assert "agreed loan repayment" not in no_loan_text
    entry["paid_amount"] = 0
    assert "₹1,000" not in _build_member_whatsapp_text(entry, month, settings, lang="en")


def test_loan_history_includes_pending_requests(tmp_path):
    server = create_server(tmp_path / "pending-loan.db", host="127.0.0.1", port=0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        code, member_body = _req(f"{base}/api/members", "POST", {"name": "Pending Borrower"})
        assert code == 201
        member_id = json.loads(member_body)["id"]
        code, month_body = _req(f"{base}/api/months", "POST", {"year": 2026, "month": 1})
        assert code == 201
        month_id = json.loads(month_body)["id"]
        code, _ = _req(
            f"{base}/api/months/{month_id}/loans",
            "POST",
            {"member_id": member_id, "amount": 12000, "purpose": "Education", "status": "REQUESTED"},
        )
        assert code == 201

        code, history_body = _req(f"{base}/api/loans/history")
        assert code == 200
        history = json.loads(history_body)
        assert history["summary"]["borrower_count"] == 1
        assert history["summary"]["active_borrowers"] == 0
        assert history["summary"]["pending_requests"] == 1
        assert history["borrowers"][0]["current_status"] == "PENDING"
        assert history["history"][0]["status"] == "REQUESTED"

        code, disbursed_body = _req(
            f"{base}/api/loans/{history['history'][0]['id']}",
            "PATCH",
            {"status": "DISBURSED"},
        )
        assert code == 200
        assert json.loads(disbursed_body)["status"] == "DISBURSED"
        code, history_body = _req(f"{base}/api/loans/history")
        assert code == 200
        history = json.loads(history_body)
        assert history["summary"]["pending_requests"] == 0
        assert history["borrowers"][0]["current_status"] == "ACTIVE"
        assert history["borrowers"][0]["current_loan_balance"] == 12000
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_removing_treasurer_pin_requires_current_pin(tmp_path):
    server = create_server(tmp_path / "pin-removal.db", host="127.0.0.1", port=0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        code, pin_body = _req(f"{base}/api/auth/pin", "POST", {"pin": "4321"})
        assert code == 200
        token = json.loads(pin_body)["token"]
        headers = {"X-Treasurer-Token": token}

        try:
            _req(
                f"{base}/api/auth/pin",
                "POST",
                {"pin": "", "current_pin": "0000"},
                headers=headers,
            )
            assert False, "Expected HTTP 401 for incorrect current PIN"
        except urllib.error.HTTPError as err:
            assert err.code == 401

        code, status_body = _req(f"{base}/api/auth/status")
        assert code == 200
        assert json.loads(status_body)["pin_enabled"] is True

        code, removed_body = _req(
            f"{base}/api/auth/pin",
            "POST",
            {"pin": "", "current_pin": "4321"},
            headers=headers,
        )
        assert code == 200
        assert json.loads(removed_body)["pin_enabled"] is False
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_api_responses_include_modern_security_headers(tmp_path):
    server = create_server(
        tmp_path / "response-headers.db",
        host="127.0.0.1",
        port=0,
        enable_auto_backup=False,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health") as response:
            assert response.headers["Cache-Control"] == "no-store"
            assert response.headers["X-Content-Type-Options"] == "nosniff"
            assert response.headers["X-Frame-Options"] == "DENY"
            assert response.headers["Referrer-Policy"] == "no-referrer"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_full_ledger_workflow_and_rollover(tmp_path):
    db_file = tmp_path / "test_society.db"
    server = create_server(db_file, host="127.0.0.1", port=0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        # 1. Create member & month
        code, body = _req(
            f"{base}/api/members",
            "POST",
            {"name": "Test Member", "sr_no": 1, "phone": "+91 9876543210"},
        )
        assert code == 201
        created_member = json.loads(body)
        member_id = created_member["id"]
        assert created_member["phone"] == "+91 9876543210"

        code, body = _req(f"{base}/api/months", "POST", {"year": 2025, "month": 12, "opening_cash": 100000})
        assert code == 201
        month_id = json.loads(body)["id"]

        # 2. Update entry with auto 1% interest on opening balance 50,000 -> 500
        code, body = _req(
            f"{base}/api/months/{month_id}/entries/{member_id}",
            "PUT",
            {
                "share": 1000,
                "original_loan_amount": 50000,
                "opening_loan_balance": 50000,
                "repaid_amount": 2000,
                "fine": 20,
                "total_share": 36000,
                "paid_status": "PAID",
            },
        )
        assert code == 200
        entry = json.loads(body)
        assert entry["interest"] == 500
        assert entry["closing_loan_balance"] == 48000
        assert entry["total_payable"] == 3520

        # 3. Record approved loan of 20,000
        code, body = _req(
            f"{base}/api/months/{month_id}/loans",
            "POST",
            {"member_id": member_id, "amount": 20000, "purpose": "Medical", "status": "DISBURSED"},
        )
        assert code == 201

        code, history_body = _req(f"{base}/api/loans/history")
        assert code == 200
        loan_history = json.loads(history_body)
        assert loan_history["summary"]["borrower_count"] == 1
        assert loan_history["summary"]["active_borrowers"] == 1
        assert loan_history["summary"]["total_current_outstanding"] == 68000
        assert loan_history["borrowers"][0]["loans_taken"] == 2
        assert {loan["status"] for loan in loan_history["history"]} == {"DISBURSED", "LEGACY"}

        code, wa_body = _req(f"{base}/api/months/{month_id}/whatsapp")
        assert code == 200
        current_month_message = json.loads(wa_body)["members"][0]["message_en"]
        assert "Remaining Loan: ₹68,000" in current_month_message

        # 4. Rollover to Jan 2026: closing cash = 100000 + 3520 - 20000 = 83520
        #    opening balance = 48000 + 20000 = 68000 -> interest = 680
        code, body = _req(f"{base}/api/months/{month_id}/rollover", "POST", {})
        assert code == 201
        next_sheet = json.loads(body)
        assert next_sheet["month"]["year"] == 2026
        assert next_sheet["month"]["month"] == 1
        assert next_sheet["month"]["opening_cash"] == 83520
        next_entry = next_sheet["entries"][0]
        assert next_entry["opening_loan_balance"] == 68000
        assert next_entry["interest"] == 680
        assert next_entry["total_share"] == 37000

        # 5. CSV export & WhatsApp generator work
        code, csv_text = _req(f"{base}/api/months/{month_id}/export")
        assert code == 200
        assert "Test Member" in csv_text

        code, wa_body = _req(f"{base}/api/months/{next_sheet['month']['id']}/whatsapp")
        assert code == 200
        whatsapp = json.loads(wa_body)
        assert "जानेवारी 2026" in whatsapp["reminder_mr"]
        member_message = whatsapp["members"][0]
        assert member_message["normalized_phone"] == "919876543210"
        assert "agreed loan repayment" in member_message["message_en"]
        assert "Total Payable" not in member_message["message_en"]
        assert "Test Member - ₹" not in whatsapp["reminder_en"]

        # 6. Shareable A4 PDF report page works (single month + all months archive)
        code, report_html = _req(f"{base}/report/{month_id}")
        assert code == 200
        assert "Save / Export PDF" in report_html
        assert "Test Member" in report_html
        assert "83,520" in report_html

        code, all_html = _req(f"{base}/report/all")
        assert code == 200
        assert "Complete Archive Report" in all_html
        assert "December 2025" in all_html
        assert "January 2026" in all_html

        code, all_csv = _req(f"{base}/api/export/all.csv")
        assert code == 200
        assert "2025,December" in all_csv
        assert "2026,January" in all_csv

        # 7. Auto-backup created during rollover & one-click restore works
        code, backups_body = _req(f"{base}/api/backups")
        assert code == 200
        backups = json.loads(backups_body)
        assert any(b["reason"] == "pre-rollover-2025-12" for b in backups)
        pre_rollover_name = next(b["filename"] for b in backups if b["reason"] == "pre-rollover-2025-12")

        # Restore pre-rollover snapshot -> January 2026 disappears and safety pre-restore backup is saved
        code, restore_body = _req(f"{base}/api/backups/{pre_rollover_name}/restore", "POST", {})
        assert code == 200
        restore_res = json.loads(restore_body)
        assert restore_res["safety_backup"]["reason"] == "pre-restore"

        code, months_after = _req(f"{base}/api/months")
        assert code == 200
        parsed_months = json.loads(months_after)
        assert len(parsed_months) == 1
        assert parsed_months[0]["month"] == 12
        assert parsed_months[0]["status"] == "OPEN"

        # Path traversal is rejected
        import urllib.error
        try:
            _req(f"{base}/api/backups/..%2Fsecret.db/restore", "POST", {})
            assert False, "Expected HTTP 400 for invalid backup filename"
        except urllib.error.HTTPError as err:
            assert err.code == 400

        # 8. Auto late fine by payment date (paid Dec 22 vs due Dec 20 at ₹10/day -> ₹20)
        #    and Credit/Due carry-forward into next month
        code, entry_body = _req(
            f"{base}/api/months/{month_id}/entries/{member_id}",
            "PUT",
            {"payment_date": "2025-12-22", "closing_credit": 100, "closing_due": 0, "auto_calc": True},
        )
        assert code == 200
        updated = json.loads(entry_body)
        assert updated["fine"] == 20
        assert updated["closing_credit"] == 100

        code, rollover2 = _req(f"{base}/api/months/{month_id}/rollover", "POST", {})
        assert code == 201
        r2_entry = json.loads(rollover2)["entries"][0]
        assert r2_entry["opening_credit"] == 100
        # share 1000 + interest 680 - opening_credit 100 = 1580
        assert r2_entry["total_payable"] == 1580

        # 9. Treasurer PIN lock: read remains open, writes return 403 until unlocked
        code, pin_body = _req(f"{base}/api/auth/pin", "POST", {"pin": "4321"})
        assert code == 200
        token = json.loads(pin_body)["token"]
        assert token

        # Ensure PIN hash never leaks in /api/settings
        code, settings_body = _req(f"{base}/api/settings")
        assert "treasurer_pin_hash" not in json.loads(settings_body)

        # Read works without token
        code, _ = _req(f"{base}/api/months")
        assert code == 200

        # Write blocked without token
        try:
            _req(f"{base}/api/members", "POST", {"name": "Blocked Member"})
            assert False, "Expected HTTP 403 when locked"
        except urllib.error.HTTPError as err:
            assert err.code == 403

        # Wrong PIN rejected with 401
        try:
            _req(f"{base}/api/auth/unlock", "POST", {"pin": "0000"})
            assert False, "Expected HTTP 401 for wrong PIN"
        except urllib.error.HTTPError as err:
            assert err.code == 401

        # Unlock succeeds & write works with X-Treasurer-Token
        code, unlock_body = _req(f"{base}/api/auth/unlock", "POST", {"pin": "4321"})
        assert code == 200
        tok2 = json.loads(unlock_body)["token"]
        code, _ = _req(f"{base}/api/members", "POST", {"name": "Allowed Member"}, headers={"X-Treasurer-Token": tok2})
        assert code == 201

        # 10. New-month defaults auto-fill from latest closing balance & members include share/loan stats
        code, defs_body = _req(f"{base}/api/months/next-defaults")
        assert code == 200
        defs = json.loads(defs_body)
        assert defs["year"] == 2026
        assert defs["month"] == 2
        assert defs["source"] == "January 2026"

        code, members_body = _req(f"{base}/api/members")
        assert code == 200
        members_list = json.loads(members_body)
        tm = next(m for m in members_list if m["name"] == "Test Member")
        assert tm["total_share"] == 37000
        assert tm["current_loan_balance"] == 68000
        assert tm["total_interest_paid"] == 500

        # 11. Multi-society isolation: second society has separate DB, members, and reports
        code, soc_body = _req(
            f"{base}/api/societies",
            "POST",
            {"name": "Second Group", "currency": "$", "monthly_share": 500, "start_year": 2026, "start_month": 3},
        )
        assert code == 201
        soc2_id = json.loads(soc_body)["id"]
        assert soc2_id == "second-group"

        code, _ = _req(
            f"{base}/api/members",
            "POST",
            {"name": "Second Society Member"},
            headers={"X-Society-Id": soc2_id},
        )
        assert code == 201

        # Verify default society does NOT see second society's member
        code, def_members = _req(f"{base}/api/members")
        assert all(m["name"] != "Second Society Member" for m in json.loads(def_members))

        # Verify second society sees only its own member and settings
        code, soc2_members = _req(f"{base}/api/members", headers={"X-Society-Id": soc2_id})
        assert [m["name"] for m in json.loads(soc2_members)] == ["Second Society Member"]
        code, soc2_settings = _req(f"{base}/api/settings?society={soc2_id}")
        assert json.loads(soc2_settings)["currency"] == "$"

        # Verify societies list includes both
        code, soc_list_body = _req(f"{base}/api/societies")
        assert code == 200
        ids = {s["id"] for s in json.loads(soc_list_body)}
        assert {"default", "second-group"} <= ids

        # Delete non-default society works; deleting default is rejected
        code, _ = _req(f"{base}/api/societies/{soc2_id}", "DELETE")
        assert code == 200
        try:
            _req(f"{base}/api/societies/default", "DELETE")
            assert False, "Expected HTTP 400 when deleting default society"
        except urllib.error.HTTPError as err:
            assert err.code == 400
    finally:
        server.shutdown()
        server.server_close()
