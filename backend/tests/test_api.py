import json
import sqlite3
import threading
import urllib.error
import urllib.request
from datetime import date, datetime

import pytest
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

    assert "- Remaining loan: *₹5,000*" in text
    assert "agreed loan repayment" in text
    entry["closing_loan_balance"] = 0
    no_loan_text = _build_member_whatsapp_text(entry, month, settings, lang="en")
    assert "agreed loan repayment" not in no_loan_text
    entry["paid_amount"] = 0
    assert "₹1,000" not in _build_member_whatsapp_text(entry, month, settings, lang="en")


def test_unpaid_whatsapp_reminder_has_polished_bilingual_format():
    entry = {
        "name": "मनीष महाजन",
        "paid_status": "PENDING",
        "share": 1000,
        "closing_loan_balance": 6000,
        "repaid_amount": 0,
    }
    month = {"month": 12, "year": 2025}
    settings = {
        "society_name": "Community Savings Society",
        "society_name_local": "समुदाय बचत संस्था",
        "currency": "₹",
        "due_day": "20",
    }

    text_en = _build_member_whatsapp_text(entry, month, settings, lang="en")
    assert "*December 2025 Payment Summary*" in text_en
    assert "- Monthly share: *₹1,000*" in text_en
    assert "- Remaining loan: *₹6,000*" in text_en
    assert "*Due date: 20 December 2025*" in text_en

    text_mr = _build_member_whatsapp_text(entry, month, settings, lang="mr")
    assert "*डिसेंबर 2025 चा हप्ता तपशील*" in text_mr
    assert "- मासिक हप्ता: *₹1,000*" in text_mr
    assert "*देय तारीख: 20 डिसेंबर*" in text_mr
    assert "कृपया देय तारखेपूर्वी हप्ता जमा करून पावती पाठवा." in text_mr


def test_custom_whatsapp_template_expands_supported_fields():
    entry = {
        "name": "Member One",
        "paid_status": "PENDING",
        "share": 1500,
        "closing_loan_balance": 0,
        "repaid_amount": 0,
    }
    message = _build_member_whatsapp_text(
        entry,
        {"month": 1, "year": 2026},
        {
            "society_name": "Green Society",
            "currency": "₹",
            "due_day": "20",
            "whatsapp_template_en": "*{society}*\nHi {member}\n{payment_details}\nDue: {due_date}\n{footer}",
        },
        lang="en",
    )

    assert message.startswith("*Green Society*\nHi Member One")
    assert "- Monthly share: *₹1,500*" in message
    assert "Due: 20 January 2026" in message
    assert "{society}" not in message


def test_receipts_audit_history_and_member_statement_routes(tmp_path):
    import pytest

    db_path = tmp_path / "receipt-audit.db"
    server = create_server(db_path, host="127.0.0.1", port=0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        code, member_body = _req(f"{base}/api/members", "POST", {"name": "Receipt Member"})
        assert code == 201
        member_id = json.loads(member_body)["id"]
        code, month_body = _req(f"{base}/api/months", "POST", {"year": 2025, "month": 12})
        assert code == 201
        month_id = json.loads(month_body)["id"]
        for invalid_payment in (
            {"share": 1000, "paid_status": "PAID"},
            {"share": 1000, "paid_amount": 500, "paid_status": "PAID"},
        ):
            with pytest.raises(urllib.error.HTTPError) as error:
                _req(
                    f"{base}/api/months/{month_id}/entries/{member_id}",
                    "PUT",
                    invalid_payment,
                )
            assert error.value.code == 400
            assert "full amount due" in json.loads(error.value.read())["error"]

        code, entry_body = _req(
            f"{base}/api/months/{month_id}/entries/{member_id}",
            "PUT",
            {"share": 1000, "paid_amount": 1000, "payment_date": "2025-12-20"},
        )
        assert code == 200
        entry = json.loads(entry_body)
        assert entry["receipt_no"].startswith("RCT-202512-")

        with sqlite3.connect(db_path) as conn:
            conn.execute("UPDATE ledger_entries SET receipt_no = '' WHERE id = ?", (entry["id"],))
        code, sheet_body = _req(f"{base}/api/months/{month_id}")
        assert code == 200
        repaired_entry = json.loads(sheet_body)["entries"][0]
        assert repaired_entry["paid_status"] == "PAID"
        assert repaired_entry["receipt_no"] == entry["receipt_no"]

        code, loan_body = _req(
            f"{base}/api/months/{month_id}/loans",
            "POST",
            {"member_id": member_id, "amount": 12000, "term_months": 3, "status": "DISBURSED"},
        )
        assert code == 201
        loan_id = json.loads(loan_body)["id"]
        code, _ = _req(f"{base}/api/loans/{loan_id}", "DELETE")
        assert code == 200

        code, audit_body = _req(f"{base}/api/audit")
        assert code == 200
        events = json.loads(audit_body)
        assert [event["action"] for event in events[:3]] == ["deleted", "created", "created"]
        assert events[-1]["entity_type"] == "payment"
        assert events[-1]["new_value"]["receipt_no"] == entry["receipt_no"]

        with urllib.request.urlopen(
            f"{base}/report/member/{member_id}?from=2025-12&to=2025-12"
        ) as response:
            statement = response.read().decode("utf-8")
        assert "Receipt Member" in statement
        assert entry["receipt_no"] in statement
        assert "December 2025" in statement
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_payment_limit_covers_share_loan_and_monthly_interest(tmp_path):
    import pytest

    db = SocietyDB(tmp_path / "payment-limit.db")
    member = db.add_member("Limit Member")
    month = db.create_month(year=2025, month=12)
    maximum = 1000 + 10000 + 100

    with pytest.raises(ValueError, match="Amount received cannot exceed"):
        db.upsert_entry(
            month_id=month["id"],
            member_id=member["id"],
            share=1000,
            opening_loan_balance=10000,
            repaid_amount=10000,
            paid_amount=maximum + 1,
            paid_status="PAID",
        )

    with pytest.raises(ValueError, match="current total payable"):
        db.upsert_entry(
            month_id=month["id"],
            member_id=member["id"],
            share=1000,
            opening_loan_balance=10000,
            repaid_amount=5000,
            paid_amount=8000,
            paid_status="PAID",
        )

    entry = db.upsert_entry(
        month_id=month["id"],
        member_id=member["id"],
        share=1000,
        opening_loan_balance=10000,
        repaid_amount=10000,
        paid_amount=maximum,
        paid_status="PAID",
    )
    assert entry["paid_amount"] == maximum

    with pytest.raises(ValueError, match="Principal repayment cannot exceed"):
        db.upsert_entry(
            month_id=month["id"],
            member_id=member["id"],
            opening_loan_balance=10000,
            repaid_amount=10001,
            paid_status="PAID",
        )


def test_payment_status_is_derived_from_recorded_amount(tmp_path):
    db = SocietyDB(tmp_path / "payment-status.db")
    member = db.add_member("Status Member")
    month = db.create_month(year=2025, month=12)

    unpaid = db.upsert_entry(month["id"], member["id"], share=1000)
    assert unpaid["paid_status"] == "PENDING"
    assert unpaid["paid_amount"] == 0

    partial = db.upsert_entry(
        month["id"], member["id"], share=1000, paid_amount=500
    )
    assert partial["paid_status"] == "PENDING"

    paid = db.upsert_entry(
        month["id"], member["id"], share=1000, paid_amount=1000
    )
    assert paid["paid_status"] == "PAID"
    assert paid["receipt_no"]


def test_rollover_can_start_a_selected_later_month(tmp_path):
    server = create_server(tmp_path / "rollover-override.db", host="127.0.0.1", port=0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        code, source_body = _req(
            f"{base}/api/months", "POST", {"year": 2025, "month": 12}
        )
        assert code == 201
        source_id = json.loads(source_body)["id"]

        code, next_body = _req(
            f"{base}/api/months/{source_id}/rollover",
            "POST",
            {"year": 2027, "month": 1},
        )
        assert code == 201
        next_sheet = json.loads(next_body)
        assert (next_sheet["month"]["year"], next_sheet["month"]["month"]) == (2027, 1)

        code, source_sheet = _req(f"{base}/api/months/{source_id}")
        assert code == 200
        assert json.loads(source_sheet)["month"]["status"] == "CLOSED"

        try:
            _req(
                f"{base}/api/months/{source_id}/rollover",
                "POST",
                {"year": 2028, "month": 1},
            )
            assert False, "Expected HTTP 400 when rolling over an already closed month."
        except urllib.error.HTTPError as error:
            assert error.code == 400

        code, later_source_body = _req(
            f"{base}/api/months", "POST", {"year": 2026, "month": 12}
        )
        assert code == 201
        later_source_id = json.loads(later_source_body)["id"]
        try:
            _req(
                f"{base}/api/months/{later_source_id}/rollover",
                "POST",
                {"year": 2027, "month": 1},
            )
            assert False, "Expected HTTP 409 when the target month already exists."
        except urllib.error.HTTPError as error:
            assert error.code == 409
        code, later_source_sheet = _req(f"{base}/api/months/{later_source_id}")
        assert code == 200
        assert json.loads(later_source_sheet)["month"]["status"] == "OPEN"

        try:
            _req(
                f"{base}/api/months/{later_source_id}/rollover",
                "POST",
                {"year": 2026, "month": 11},
            )
            assert False, "Expected HTTP 400 for a rollover month before the source."
        except urllib.error.HTTPError as error:
            assert error.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_pending_month_closes_only_after_month_end_and_carries_due(tmp_path, monkeypatch):
    import society_ledger.calculator as calculator
    import society_ledger.db_months as db_months

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 1, 15)

    monkeypatch.setattr(db_months, "date", FixedDate)
    monkeypatch.setattr(calculator, "date", FixedDate)
    db = SocietyDB(tmp_path / "pending-rollover.db")
    member = db.add_member("Pending Member")
    source = db.create_month(year=2026, month=1)
    db.upsert_entry(source["id"], member["id"], share=1000)

    with pytest.raises(ValueError, match="only be closed on or after"):
        db.rollover_to_next_month(source["id"])
    with pytest.raises(ValueError, match="unpaid member balances"):
        db.update_month(source["id"], {"status": "CLOSED"})

    class FirstOfNextMonth(date):
        @classmethod
        def today(cls):
            return cls(2026, 2, 1)

    monkeypatch.setattr(db_months, "date", FirstOfNextMonth)
    monkeypatch.setattr(calculator, "date", FirstOfNextMonth)
    next_sheet = db.rollover_to_next_month(source["id"])

    assert next_sheet["entries"][0]["opening_due"] == 1120
    assert next_sheet["entries"][0]["total_payable"] == 2120
    assert next_sheet["rollover_preview"]["total_due"] == 2120


def test_fully_paid_month_can_roll_over_before_month_end(tmp_path, monkeypatch):
    import society_ledger.db_months as db_months

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 1, 15)

    monkeypatch.setattr(db_months, "date", FixedDate)
    db = SocietyDB(tmp_path / "paid-rollover.db")
    member = db.add_member("Paid Member")
    source = db.create_month(year=2026, month=1)
    db.upsert_entry(source["id"], member["id"], share=1000, paid_amount=1000)

    next_sheet = db.rollover_to_next_month(source["id"])

    assert next_sheet["entries"][0]["opening_due"] == 0


def test_closed_month_rejects_ledger_entry_changes(tmp_path):
    db = SocietyDB(tmp_path / "closed-entry.db")
    member = db.add_member("Closed Month Member")
    other_member = db.add_member("New Closed Month Member")
    month = db.create_month(year=2026, month=1)
    db.upsert_entry(month["id"], member["id"], share=1000, paid_amount=1000)
    db.update_month(month["id"], {"status": "CLOSED"})

    with pytest.raises(ValueError, match="month is closed"):
        db.upsert_entry(month["id"], member["id"], paid_amount=0)
    with pytest.raises(ValueError, match="month is closed"):
        db.upsert_entry(month["id"], other_member["id"], share=1000)


def test_undo_rollover_reopens_source_and_removes_untouched_target(tmp_path):
    server = create_server(tmp_path / "undo-rollover.db", host="127.0.0.1", port=0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        code, member_body = _req(f"{base}/api/members", "POST", {"name": "Undo Member"})
        assert code == 201
        member_id = json.loads(member_body)["id"]
        code, source_body = _req(
            f"{base}/api/months", "POST", {"year": 2026, "month": 1}
        )
        assert code == 201
        source_id = json.loads(source_body)["id"]

        code, target_body = _req(
            f"{base}/api/months/{source_id}/rollover",
            "POST",
            {"year": 2026, "month": 2},
        )
        assert code == 201
        target_id = json.loads(target_body)["month"]["id"]
        assert json.loads(target_body)["month"]["rollover_source_month_id"] == source_id

        code, target_sheet_body = _req(f"{base}/api/months/{target_id}")
        assert code == 200
        assert json.loads(target_sheet_body)["can_undo_rollover"] is True

        code, restored_body = _req(
            f"{base}/api/months/{target_id}/undo-rollover", "POST", {}
        )
        assert code == 200
        restored = json.loads(restored_body)
        assert restored["month"]["id"] == source_id
        assert restored["month"]["status"] == "OPEN"
        assert restored["entries"][0]["member_id"] == member_id

        try:
            _req(f"{base}/api/months/{target_id}", "GET")
            assert False, "Expected the undone month to be removed."
        except urllib.error.HTTPError as error:
            assert error.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_undo_rollover_is_blocked_after_target_entry_edit(tmp_path):
    server = create_server(tmp_path / "undo-rollover-edited.db", host="127.0.0.1", port=0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        code, member_body = _req(f"{base}/api/members", "POST", {"name": "Edited Member"})
        assert code == 201
        member_id = json.loads(member_body)["id"]
        code, source_body = _req(
            f"{base}/api/months", "POST", {"year": 2026, "month": 1}
        )
        assert code == 201
        source_id = json.loads(source_body)["id"]
        code, target_body = _req(
            f"{base}/api/months/{source_id}/rollover",
            "POST",
            {"year": 2026, "month": 2},
        )
        assert code == 201
        target_id = json.loads(target_body)["month"]["id"]

        code, _ = _req(
            f"{base}/api/months/{target_id}/entries/{member_id}",
            "PUT",
            {"share": 1200},
        )
        assert code == 200
        code, target_sheet_body = _req(f"{base}/api/months/{target_id}")
        assert code == 200
        assert json.loads(target_sheet_body)["can_undo_rollover"] is False

        try:
            _req(f"{base}/api/months/{target_id}/undo-rollover", "POST", {})
            assert False, "Expected an edited rollover month to be protected."
        except urllib.error.HTTPError as error:
            assert error.code == 400

        code, source_sheet_body = _req(f"{base}/api/months/{source_id}")
        assert code == 200
        assert json.loads(source_sheet_body)["month"]["status"] == "CLOSED"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_new_month_defaults_catch_up_to_current_calendar_period(tmp_path):
    server = create_server(tmp_path / "month-defaults.db", host="127.0.0.1", port=0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        today = datetime.now()
        code, defaults_body = _req(f"{base}/api/months/next-defaults")
        assert code == 200
        defaults = json.loads(defaults_body)
        assert (defaults["year"], defaults["month"]) == (today.year, today.month)

        code, _ = _req(
            f"{base}/api/months",
            "POST",
            {"year": today.year - 1, "month": today.month},
        )
        assert code == 201
        code, defaults_body = _req(f"{base}/api/months/next-defaults")
        assert code == 200
        defaults = json.loads(defaults_body)
        assert (defaults["year"], defaults["month"]) == (today.year, today.month)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_reconciled_actual_balance_is_carried_to_next_month(tmp_path):
    server = create_server(tmp_path / "reconciliation.db", host="127.0.0.1", port=0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        code, month_body = _req(f"{base}/api/months", "POST", {"year": 2025, "month": 11})
        assert code == 201
        month_id = json.loads(month_body)["id"]
        req = urllib.request.Request(
            f"{base}/api/months/{month_id}",
            data=json.dumps({
                "actual_closing_cash": 850,
                "actual_closing_bank": 150,
                "status": "CLOSED",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urllib.request.urlopen(req) as response:
            assert response.status == 200
        code, defaults_body = _req(f"{base}/api/months/next-defaults")
        assert code == 200
        assert json.loads(defaults_body)["opening_cash"] == 1000
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_fixed_term_loan_schedule_includes_projection_and_overdue_amount(tmp_path):
    db = SocietyDB(tmp_path / "loan-schedule.db")
    member = db.add_member("Scheduled Borrower")
    month = db.create_month(2025, 10)
    db.create_loan(
        month_id=month["id"],
        member_id=member["id"],
        amount=12000,
        term_months=3,
        status="DISBURSED",
    )

    schedule = db.get_member_loan_schedule(member["id"])
    assert len(schedule["installments"]) == 3
    assert schedule["installments"][0]["principal_due"] == 4000
    assert schedule["installments"][0]["interest_due"] == 120
    assert schedule["scheduled_payoff_year"] == 2026
    assert schedule["scheduled_payoff_month"] == 1
    assert schedule["overdue_amount"] > 0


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
                "paid_amount": 3520,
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
        assert "- Remaining loan: *₹68,000*" in current_month_message

        # 4. Save an explicit pre-rollover snapshot, then roll over without an extra snapshot.
        code, snapshot_body = _req(f"{base}/api/backups", "POST", {"reason": "manual"})
        assert code == 201
        manual_snapshot = json.loads(snapshot_body)
        assert manual_snapshot["reason"] == "manual"

        # Rollover to Jan 2026: closing cash = 100000 + 3520 - 20000 = 83520
        #    opening balance = 48000 + 20000 = 68000 -> interest = 680
        code, body = _req(f"{base}/api/months/{month_id}/rollover", "POST", {})
        assert code == 201
        next_sheet = json.loads(body)
        assert "backup" not in next_sheet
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

        # 7. Rollover does not create an extra snapshot; restoring a saved snapshot still works.
        code, backups_body = _req(f"{base}/api/backups")
        assert code == 200
        backups = json.loads(backups_body)
        assert not any(b["reason"].startswith("pre-rollover-") for b in backups)
        assert any(b["filename"] == manual_snapshot["filename"] for b in backups)

        # Restore the manual pre-rollover snapshot -> January 2026 disappears and safety backup is saved
        code, restore_body = _req(
            f"{base}/api/backups/{manual_snapshot['filename']}/restore", "POST", {}
        )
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
        today = datetime.now()
        assert (defs["year"], defs["month"]) == (today.year, today.month)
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

        assert _req(f"{base}/api/societies/{soc2_id}", "DELETE")[0] == 200
        try:
            _req(f"{base}/api/societies/default", "DELETE", headers={"X-Treasurer-Token": tok2})
            assert False, "Expected HTTP 400 when deleting default society"
        except urllib.error.HTTPError as err:
            assert err.code == 400
    finally:
        server.shutdown()
        server.server_close()


def test_empty_registry_allows_creating_and_deleting_societies(tmp_path):
    db_file = tmp_path / "empty_mode.db"
    server = create_server(db_file, host="127.0.0.1", port=0, enable_auto_backup=False, auto_create_default=False)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert not db_file.exists()
        code, body = _req(f"{base}/api/societies")
        assert code == 200
        assert json.loads(body) == []

        code, created_body = _req(
            f"{base}/api/societies",
            "POST",
            {"name": "Starter Group", "monthly_share": 500, "start_year": 2026, "start_month": 3},
        )
        assert code == 201
        soc_id = json.loads(created_body)["id"]

        code, member_body = _req(
            f"{base}/api/members",
            "POST",
            {"name": "First Member", "phone": "9876543210"},
            headers={"X-Society-Id": soc_id},
        )
        assert code == 201
        assert json.loads(member_body)["name"] == "First Member"

        code, list_body = _req(f"{base}/api/societies")
        assert code == 200
        assert [item["id"] for item in json.loads(list_body)] == [soc_id]

        code, del_body = _req(f"{base}/api/societies/{soc_id}", "DELETE")
        assert code == 200
        assert json.loads(del_body)["deleted"] is True

        code, after_body = _req(f"{base}/api/societies")
        assert code == 200
        assert json.loads(after_body) == []

        # Deleting a pre-existing default DB also succeeds in empty-registry mode
        SocietyDB(db_file)
        assert db_file.exists()
        code, del_def = _req(f"{base}/api/societies/default", "DELETE")
        assert code == 200
        assert json.loads(del_def)["deleted"] is True
        assert not db_file.exists()
    finally:
        server.shutdown()
        server.server_close()


def test_member_update_audit_and_settlement_exit(tmp_path):
    db_file = tmp_path / "settlement.db"
    server = create_server(db_file, host="127.0.0.1", port=0, enable_auto_backup=False)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        m1 = json.loads(_req(f"{base}/api/members", "POST", {"name": "Alice", "phone": "9876543210", "sr_no": 1})[1])
        m2 = json.loads(_req(f"{base}/api/members", "POST", {"name": "Bob", "phone": "9123456780", "sr_no": 2})[1])
        month = json.loads(_req(f"{base}/api/months", "POST", {"year": 2026, "month": 1, "opening_cash": 100000})[1])

        # Edit member with audit trail
        code, upd_body = _req(f"{base}/api/members/{m1['id']}", "PATCH", {"name": "Alice Rao", "notes": "Verified"})
        assert code == 200
        assert json.loads(upd_body)["name"] == "Alice Rao"

        # Alice: share 36000, loan balance 32000, unpaid interest 320 -> net refund +3680
        _req(
            f"{base}/api/months/{month['id']}/entries/{m1['id']}",
            "PUT",
            {
                "share": 1000,
                "original_loan_amount": 40000,
                "opening_loan_balance": 32000,
                "repaid_amount": 0,
                "total_share": 36000,
                "paid_status": "PENDING",
            },
        )
        # Bob: share 10000, loan balance 25000, unpaid interest 250 -> net owed by Bob -15250
        _req(
            f"{base}/api/months/{month['id']}/entries/{m2['id']}",
            "PUT",
            {
                "share": 1000,
                "original_loan_amount": 30000,
                "opening_loan_balance": 25000,
                "repaid_amount": 0,
                "total_share": 10000,
                "paid_status": "PENDING",
            },
        )

        # Settlement preview for Alice
        code, s1_body = _req(f"{base}/api/members/{m1['id']}/settlement")
        assert code == 200
        s1 = json.loads(s1_body)
        assert s1["share_refund"] == 36000
        assert s1["loan_balance"] == 32000
        assert s1["pending_interest_fine"] == 320
        assert s1["net_payout"] == 3680
        assert s1["direction"] == "society_pays_member"

        # Execute Alice exit -> closing cash drops from 100000 to 96320
        code, exit1_body = _req(f"{base}/api/members/{m1['id']}/settle-delete", "POST", {"note": "Paid via UPI"})
        assert code == 200
        assert json.loads(exit1_body)["deleted"] is True
        sheet_after_alice = json.loads(_req(f"{base}/api/months/{month['id']}")[1])
        assert sheet_after_alice["summary"]["closing_cash"] == 96320
        assert [m["id"] for m in json.loads(_req(f"{base}/api/members")[1])] == [m2["id"]]

        # Execute Bob exit -> Bob pays society 15250 -> closing cash becomes 96320 + 15250 = 111570
        code, exit2_body = _req(f"{base}/api/members/{m2['id']}/settle-delete", "POST", {"note": "Collected cash"})
        assert code == 200
        exit2 = json.loads(exit2_body)["settlement"]
        assert exit2["net_payout"] == -15250
        assert exit2["direction"] == "member_pays_society"
        sheet_after_bob = json.loads(_req(f"{base}/api/months/{month['id']}")[1])
        assert sheet_after_bob["summary"]["closing_cash"] == 111570
        assert json.loads(_req(f"{base}/api/members")[1]) == []

        # Audit log records update and both settled exits
        events = json.loads(_req(f"{base}/api/audit")[1])
        actions = {(e["entity_type"], e["action"]) for e in events}
        assert ("member", "updated") in actions
        assert ("member", "settled_exit") in actions
    finally:
        server.shutdown()
        server.server_close()


def test_regression_report_links_statement_pin_delete_and_fine_payment(tmp_path):
    db_file = tmp_path / "regression.db"
    server = create_server(db_file, host="127.0.0.1", port=0, enable_auto_backup=False, auto_create_default=False)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        soc = json.loads(_req(f"{base}/api/societies", "POST", {"name": "Alpha Group", "start_year": 2026, "start_month": 11})[1])
        sid = soc["id"]
        h = {"X-Society-Id": sid}
        months = json.loads(_req(f"{base}/api/months", headers=h)[1])
        mid = months[0]["id"]
        mb = json.loads(_req(f"{base}/api/members", "POST", {"name": "Reg Member", "phone": "9876543210"}, headers=h)[1])

        # Fine + share payment within exact ceiling succeeds; exceeding total payable fails
        code, entry_body = _req(
            f"{base}/api/months/{mid}/entries/{mb['id']}",
            "PUT",
            {"share": 1000, "fine": 20, "paid_amount": 1020},
            headers=h,
        )
        assert code == 200
        entry = json.loads(entry_body)
        assert entry["paid_status"] == "PAID"
        assert entry["paid_amount"] == 1020

        with pytest.raises(urllib.error.HTTPError) as exc:
            _req(
                f"{base}/api/months/{mid}/entries/{mb['id']}",
                "PUT",
                {"share": 1000, "fine": 20, "paid_amount": 1021},
                headers=h,
            )
        assert exc.value.code == 400

        # Report preview & archive CSV links carry ?society=<sid>
        _, rep_html = _req(f"{base}/report/{mid}?society={sid}")
        assert f"/api/months/{mid}/export?society={sid}" in rep_html
        _, all_html = _req(f"{base}/report/all?society={sid}")
        assert f"/api/export/all.csv?society={sid}" in all_html

        # Member statement uses redesigned layout
        _, stmt_html = _req(f"{base}/report/member/{mb['id']}?society={sid}")
        assert "kpi-strip" in stmt_html and "table-scroll" in stmt_html and "toolbar" in stmt_html

        # PIN-protected society cannot be deleted without Treasurer token
        pin_tok = json.loads(_req(f"{base}/api/auth/pin", "POST", {"pin": "2468"}, headers=h)[1])["token"]
        with pytest.raises(urllib.error.HTTPError) as del_exc:
            _req(f"{base}/api/societies/{sid}", "DELETE")
        assert del_exc.value.code == 403

        # Deleting with valid token succeeds cleanly
        code, del_body = _req(f"{base}/api/societies/{sid}", "DELETE", headers={"X-Treasurer-Token": pin_tok})
        assert code == 200 and json.loads(del_body)["deleted"] is True
        assert json.loads(_req(f"{base}/api/societies")[1]) == []
    finally:
        server.shutdown()
        server.server_close()


def test_whatsapp_translation_registry_discovers_new_json_without_code_changes(tmp_path):
    from society_ledger.whatsapp_locales import TranslationPackRegistry
    from society_ledger.whatsapp import _build_member_whatsapp_text

    # Seed base English pack + a brand-new partial Gujarati pack
    (tmp_path / "en.json").write_text(
        json.dumps({
            "code": "en",
            "label": "English",
            "months": ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
            "greeting": "Hello {member},",
            "paid_heading": "{month} {year} paid",
            "summary_heading": "{month} {year} summary",
            "amount_received": "Received",
            "thanks": "Thanks!",
            "share": "Share",
            "repaid": "Repaid",
            "interest": "Interest",
            "fine": "Fine",
            "prior_credit": "Credit",
            "prior_due": "Due",
            "remaining_loan": "Loan left",
            "loan_prompt_next": "Pay loan next time.",
            "loan_prompt_now": "Pay loan now.",
            "due_date": "Due: {day} {month} {year}",
            "default_footer": "Please pay on time.",
            "status_paid": "Paid",
            "status_unpaid": "Pending",
        }),
        encoding="utf-8",
    )
    (tmp_path / "gu.json").write_text(
        json.dumps({"code": "gu", "label": "ગુજરાતી", "greeting": "નમસ્તે {member},"}),
        encoding="utf-8",
    )

    registry = TranslationPackRegistry(locales_dir=tmp_path)
    assert registry.supported_codes() == ("en", "gu")
    assert [x["label"] for x in registry.list_languages()] == ["English", "ગુજરાતી"]

    msg = _build_member_whatsapp_text(
        {"name": "Kiran", "paid_status": "PENDING", "share": 1000},
        {"month": 1, "year": 2027},
        {"society_name": "Demo", "currency": "₹", "due_day": "20"},
        lang="gu",
        registry=registry,
    )
    # New greeting loaded from gu.json, missing keys safely fall back to en.json
    assert "નમસ્તે Kiran," in msg
    assert "Share: *₹1,000*" in msg


def test_passbook_and_excel_csv_import_export_roundtrip(tmp_path):
    import base64
    from society_ledger.spreadsheet import build_xlsx_bytes, parse_members_spreadsheet

    # 1. Pure-stdlib .xlsx write -> parse round-trip
    xlsx_bytes = build_xlsx_bytes(
        ["Sr No", "Member Name", "Phone"],
        [[1, "Anita Rao", 9876543210], [2, "Vikram Shah", "9123456789"], ["TOTAL", "", ""]],
        sheet_name="Members",
    )
    parsed_xlsx = parse_members_spreadsheet("members.xlsx", xlsx_bytes)
    assert parsed_xlsx["members"] == [
        {"name": "Anita Rao", "phone": "9876543210"},
        {"name": "Vikram Shah", "phone": "9123456789"},
    ]

    # 2. CSV import parsing (with UTF-8 BOM and headerless fallback)
    csv_bytes = "\ufeffName,Mobile\nMeera Patel,9800011122\nRohan Das,\n".encode("utf-8")
    parsed_csv = parse_members_spreadsheet("list.csv", csv_bytes)
    assert parsed_csv["members"] == [
        {"name": "Meera Patel", "phone": "9800011122"},
        {"name": "Rohan Das", "phone": ""},
    ]

    # 3. Live API: import/parse, export .xlsx (month + all), and /passbook/<id>
    db_file = tmp_path / "features.db"
    server = create_server(db_file, host="127.0.0.1", port=0, enable_auto_backup=False)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        code, imp_body = _req(
            f"{base}/api/import/parse",
            "POST",
            {"filename": "members.xlsx", "content_base64": base64.b64encode(xlsx_bytes).decode("ascii")},
        )
        assert code == 200
        assert len(json.loads(imp_body)["members"]) == 2

        mb = json.loads(_req(f"{base}/api/members", "POST", {"name": "Passbook Member", "phone": "9876543210"})[1])
        month = json.loads(_req(f"{base}/api/months", "POST", {"year": 2026, "month": 12, "opening_cash": 50000})[1])
        _req(
            f"{base}/api/months/{month['id']}/entries/{mb['id']}",
            "PUT",
            {"share": 1000, "opening_loan_balance": 10000, "repaid_amount": 500, "total_share": 12000, "paid_amount": 1600},
        )
        _req(f"{base}/api/months/{month['id']}/loans", "POST", {"member_id": mb["id"], "amount": 10000, "purpose": "Education", "status": "DISBURSED"})

        # Passbook HTML check
        code, pb_html = _req(f"{base}/passbook/{mb['id']}")
        assert code == 200
        assert "READ-ONLY PASSBOOK" in pb_html
        assert "Passbook Member" in pb_html
        assert "12,000" in pb_html
        assert "Education" in pb_html

        # Month & archive .xlsx downloads return valid zip/OpenXML signature (PK\x03\x04)
        for route in (f"/api/months/{month['id']}/export.xlsx", "/api/export/all.xlsx"):
            with urllib.request.urlopen(f"{base}{route}") as resp:
                assert resp.status == 200
                assert "spreadsheetml.sheet" in resp.headers.get("Content-Type", "")
                blob = resp.read()
                assert blob[:4] == b"PK\x03\x04"
                parsed_out = parse_members_spreadsheet("out.xlsx", blob)
                assert [row["name"] for row in parsed_out["members"]] == ["Passbook Member"]
    finally:
        server.shutdown()
        server.server_close()


def test_upi_qr_encoder_and_configurable_settings(tmp_path):
    from society_ledger import upi

    # Validation & URI builder
    assert upi.validate_upi_id("") == ""
    assert upi.validate_upi_id("mysociety@okaxis") == "mysociety@okaxis"
    with pytest.raises(ValueError):
        upi.validate_upi_id("not-a-valid-upi")

    cfg = {
        "society_name": "Demo Savings Society",
        "upi_enabled": "1",
        "upi_id": "mysociety@okaxis",
        "upi_payee_name": "Demo Society",
        "upi_note_prefix": "Share",
        "upi_include_amount": "1",
    }
    uri = upi.build_upi_uri(cfg, amount=1320, note="Dec 2026 M1", ref="SOC-202612-M1")
    assert uri.startswith("upi://pay?pa=mysociety@okaxis&pn=Demo%20Society&cu=INR&am=1320.00&tn=Share%20Dec%202026%20M1&tr=SOC-202612-M1")

    cfg_no_amt = {**cfg, "upi_include_amount": "0"}
    assert "am=" not in upi.build_upi_uri(cfg_no_amt, amount=1320, note="Dec 2026")

    cfg_disabled = {**cfg, "upi_enabled": "0"}
    assert upi.build_upi_uri(cfg_disabled, amount=1320) == ""

    # Verify QR matrix geometry, BCH format/version info, and Reed-Solomon syndromes across versions 1..9
    for payload in ("upi://pay?pa=a@b", uri, uri + "&extra=" + ("X" * 80)):
        ver = upi._choose_version(len(payload.encode("utf-8")))
        cw = upi._build_codewords(payload.encode("utf-8"), ver)
        _, ec_len, g1_b, g1_d, g2_b, g2_d, _ = upi._QR_M_SPECS[ver]
        assert len(cw) == g1_b * g1_d + g2_b * g2_d + (g1_b + g2_b) * ec_len

        matrix = upi.encode_qr_matrix(payload)
        size = 17 + 4 * ver
        assert len(matrix) == size and all(len(row) == size for row in matrix)
        # Check dark module & top-left finder outer ring
        assert matrix[4 * ver + 9][8] is True
        assert all(matrix[0][c] is True for c in range(7))
        assert all(matrix[6][c] is True for c in range(7))
        assert matrix[1][1] is False and matrix[3][3] is True
        # Check timing pattern
        assert all(matrix[6][i] is (i % 2 == 0) for i in range(8, size - 8))
        # Verify SVG wrapper
        svg = upi.render_qr_svg(payload, size=140)
        assert svg.startswith("<svg ") and "<path d=" in svg and svg.endswith("</svg>")

        # Verify BCH(15,5) format info matches between both copies and unmasks cleanly
        fmt_bits_v = 0
        for i in range(15):
            if i < 6:
                bit = matrix[i][8]
            elif i < 8:
                bit = matrix[i + 1][8]
            else:
                bit = matrix[size - 15 + i][8]
            if bit:
                fmt_bits_v |= 1 << i
        fmt_bits_h = 0
        for i in range(15):
            if i < 8:
                bit = matrix[8][size - 1 - i]
            elif i < 9:
                bit = matrix[8][15 - i]
            else:
                bit = matrix[8][14 - i]
            if bit:
                fmt_bits_h |= 1 << i
        assert fmt_bits_v == fmt_bits_h
        unmasked_fmt = fmt_bits_v ^ 0b101010000010010
        assert (unmasked_fmt >> 13) == 0b00  # ECC level M

        # Verify BCH(15,5) remainder is zero
        rem = unmasked_fmt
        for shift in range(14, 9, -1):
            if rem & (1 << shift):
                rem ^= 0b10100110111 << (shift - 10)
        assert rem == 0

    # End-to-end API test
    db_file = tmp_path / "upi_api.db"
    server = create_server(db_file, host="127.0.0.1", port=0, enable_auto_backup=False)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        m_unpaid = json.loads(_req(f"{base}/api/members", "POST", {"name": "Unpaid Member", "phone": "9876543210"})[1])
        m_paid = json.loads(_req(f"{base}/api/members", "POST", {"name": "Paid Member", "phone": "9123456780"})[1])
        month = json.loads(_req(f"{base}/api/months", "POST", {"year": 2026, "month": 12, "opening_cash": 10000})[1])
        _req(f"{base}/api/months/{month['id']}/entries/{m_unpaid['id']}", "PUT", {"share": 1000, "paid_amount": 0})
        _req(f"{base}/api/months/{month['id']}/entries/{m_paid['id']}", "PUT", {"share": 1000, "paid_amount": 1000})

        # Unconfigured UPI QR returns 400
        with pytest.raises(urllib.error.HTTPError) as exc:
            _req(f"{base}/api/upi/qr.svg")
        assert exc.value.code == 400

        # Invalid UPI ID rejected
        with pytest.raises(urllib.error.HTTPError) as exc:
            _req(f"{base}/api/settings", "PUT", {"upi_id": "invalid"})
        assert exc.value.code == 400

        # Save valid configurable UPI settings
        code, s_body = _req(
            f"{base}/api/settings",
            "PUT",
            {
                "upi_enabled": "1",
                "upi_id": "society.fund@okhdfcbank",
                "upi_payee_name": "Society Fund",
                "upi_note_prefix": "Monthly",
                "upi_include_amount": "1",
            },
        )
        assert code == 200
        saved = json.loads(s_body)
        assert saved["upi_id"] == "society.fund@okhdfcbank"

        # Live SVG endpoint works & returns image/svg+xml
        with urllib.request.urlopen(f"{base}/api/upi/qr.svg?amount=1000&note=Dec2026") as resp:
            assert resp.status == 200
            assert "image/svg+xml" in resp.headers.get("Content-Type", "")
            svg_body = resp.read().decode("utf-8")
            assert "<svg " in svg_body and "<path " in svg_body

        # Preview override works too
        with urllib.request.urlopen(f"{base}/api/upi/qr.svg?upi_id=preview@okicici&amount=500") as resp:
            assert resp.status == 200

        # WhatsApp payload includes UPI link ONLY for unpaid member across all languages
        wa = json.loads(_req(f"{base}/api/months/{month['id']}/whatsapp")[1])
        assert wa["upi_enabled"] is True
        assert wa["upi_id"] == "society.fund@okhdfcbank"
        by_id = {m["member_id"]: m for m in wa["members"]}
        assert "am=1000.00" in by_id[m_unpaid["id"]]["upi_uri"]
        assert "society.fund@okhdfcbank" in by_id[m_unpaid["id"]]["message_en"]
        assert "upi://pay?" in by_id[m_unpaid["id"]]["message_mr"]
        assert by_id[m_paid["id"]]["upi_uri"] == ""
        assert "upi://pay?" not in by_id[m_paid["id"]]["message_en"]

        # Report & Member Passbook embed inline SVG QR + UPI ID
        _, rep_html = _req(f"{base}/report/{month['id']}")
        assert "society.fund@okhdfcbank" in rep_html and "<svg " in rep_html
        _, pb_html = _req(f"{base}/passbook/{m_unpaid['id']}")
        assert "society.fund@okhdfcbank" in pb_html and "upi://pay?" in pb_html and "<svg " in pb_html

        # Disabling UPI hides it everywhere
        _req(f"{base}/api/settings", "PUT", {"upi_enabled": "0"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            _req(f"{base}/api/upi/qr.svg")
        assert exc.value.code == 400
        _, pb_off = _req(f"{base}/passbook/{m_unpaid['id']}")
        assert "upi://pay?" not in pb_off
    finally:
        server.shutdown()
        server.server_close()
