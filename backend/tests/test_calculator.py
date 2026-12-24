from datetime import date

from society_ledger.calculator import (
    calculate_carry_forward,
    calculate_closing_balance,
    calculate_days_late,
    calculate_late_fine,
    calculate_month_summary,
    calculate_monthly_interest,
    calculate_next_opening_balance,
    calculate_row_total,
    calculate_rollover_carry_forward,
)


def test_one_percent_monthly_interest_matches_register():
    # Matches actual register entries: interest is 1% on opening loan balance
    assert calculate_monthly_interest(12000, 1.0) == 120
    assert calculate_monthly_interest(46000, 1.0) == 460
    assert calculate_monthly_interest(5000, 1.0) == 50
    assert calculate_monthly_interest(3000, 1.0) == 30
    assert calculate_monthly_interest(33000, 1.0) == 330
    assert calculate_monthly_interest(0, 1.0) == 0


def test_configurable_interest_basis_and_rounding():
    # Opening balance basis (default): 33,000 * 1% = 330
    assert calculate_monthly_interest(33000, 1.0, repaid_amount=3000, interest_basis="opening") == 330
    # Closing balance basis: (33,000 - 3,000) * 1% = 300
    assert calculate_monthly_interest(33000, 1.0, repaid_amount=3000, interest_basis="closing") == 300
    # Rounding options
    assert calculate_monthly_interest(1005, 1.5, rounding="up") == 16
    assert calculate_monthly_interest(1005, 1.5, rounding="down") == 15
    assert calculate_monthly_interest(1005, 1.5, rounding="nearest") == 15


def test_late_fine_per_day():
    assert calculate_late_fine(0, 10) == 0
    assert calculate_late_fine(2, 10) == 20
    assert calculate_late_fine(5, 10) == 50


def test_late_fine_by_payment_date():
    assert calculate_days_late("2025-12-20", 2025, 12, 20) == 0
    assert calculate_days_late("2025-12-18", 2025, 12, 20) == 0
    assert calculate_days_late("2025-12-22", 2025, 12, 20) == 2
    assert calculate_late_fine(calculate_days_late("2025-12-22", 2025, 12, 20), 10) == 20
    # Short month clamping (Feb 2026 has 28 days)
    assert calculate_days_late("2026-03-01", 2026, 2, 31) == 1


def test_credit_and_due_carry_forward():
    assert calculate_row_total(1000, 1000, 300, 0, opening_due=360, opening_credit=0) == 2660
    assert calculate_row_total(1000, 1000, 300, 0, opening_due=0, opening_credit=100) == 2200
    assert calculate_carry_forward(2300, 2400) == (100, 0)
    assert calculate_carry_forward(2300, 1940) == (0, 360)
    assert calculate_carry_forward(2300, 2300) == (0, 0)


def test_rollover_carries_unpaid_balances_and_accrues_only_remaining_fine():
    result = calculate_rollover_carry_forward(
        [
            {"member_id": 1, "total_payable": 1000, "paid_amount": 0, "fine": 0},
            {"member_id": 2, "total_payable": 1020, "paid_amount": 500, "fine": 20},
            {"member_id": 3, "total_payable": 1020, "paid_amount": 1020, "fine": 20},
        ],
        year=2026,
        month=3,
        due_day=20,
        fine_per_day=10,
        as_of=date(2026, 3, 25),
    )

    assert result["balances"] == {
        1: {"closing_credit": 0, "closing_due": 1050},
        2: {"closing_credit": 0, "closing_due": 550},
        3: {"closing_credit": 0, "closing_due": 0},
    }
    assert result["pending_member_count"] == 2
    assert result["total_due"] == 1600
    assert result["additional_fines"] == 80


def test_auto_backup_frequency_and_pruning(tmp_path):
    from society_ledger.db import SocietyDB
    import time

    db = SocietyDB(tmp_path / "auto.db")
    db.update_settings({"auto_backup_frequency": "hourly", "auto_backup_keep": "2"})

    # First call creates an auto-hourly backup
    b1 = db.maybe_run_auto_backup()
    assert b1 is not None
    assert b1["reason"] == "auto-hourly"

    # Immediate second call skips because interval hasn't elapsed
    assert db.maybe_run_auto_backup() is None

    # Simulating 2 hours later creates another auto-hourly backup
    b2 = db.maybe_run_auto_backup(now_epoch=time.time() + 7200)
    assert b2 is not None

    # Third call 4 hours later prunes back down to keep=2
    b3 = db.maybe_run_auto_backup(now_epoch=time.time() + 14400)
    assert b3 is not None
    auto_left = [b for b in db.list_backups() if b["reason"].startswith("auto-")]
    assert len(auto_left) == 2

    # Off disables auto-backup
    db.update_settings({"auto_backup_frequency": "off"})
    assert db.maybe_run_auto_backup(now_epoch=time.time() + 999999) is None


def test_max_members_limit_enforced(tmp_path):
    import pytest
    from society_ledger.db import SocietyDB

    db = SocietyDB(tmp_path / "cap.db")
    db.update_settings({"max_members": "2"})
    db.add_member("Member 1")
    db.add_member("Member 2")
    with pytest.raises(ValueError, match="Member limit reached"):
        db.add_member("Member 3")

    # 0 means unlimited
    db.update_settings({"max_members": "0"})
    m3 = db.add_member("Member 3")
    assert m3["name"] == "Member 3"


def test_row_total_and_closing_balance():
    # Member with 33,000 opening, 3,000 repaid, 330 interest, 20 fine -> 4,350
    assert calculate_closing_balance(33000, 3000) == 30000
    assert calculate_row_total(1000, 3000, 330, 20) == 4350
    # Final payoff cannot go negative
    assert calculate_closing_balance(3000, 3500) == 0


def test_rollover_adds_new_loan():
    assert calculate_next_opening_balance(0, 20000) == 20000
    assert calculate_next_opening_balance(29000, 35000) == 64000


def test_month_summary_cash_reconciliation():
    entries = [
        {"share": 1000, "repaid_amount": 7000, "interest": 120, "fine": 0, "total_payable": 8120, "paid_amount": 8120, "closing_loan_balance": 5000, "paid_status": "PAID"},
        {"share": 1000, "repaid_amount": 3000, "interest": 330, "fine": 20, "total_payable": 4350, "paid_amount": 4350, "closing_loan_balance": 30000, "paid_status": "PAID"},
    ]
    summary = calculate_month_summary(entries, opening_cash=100000, extra_adjustment=4000, loans_disbursed=20000)
    assert summary["total_share_collected"] == 2000
    assert summary["total_repaid"] == 10000
    assert summary["total_interest"] == 450
    assert summary["total_fine"] == 20
    assert summary["total_collected"] == 12470
    assert summary["total_available"] == 116470
    assert summary["closing_cash"] == 96470
    assert summary["paid_members"] == 2


def test_unpaid_amounts_do_not_increase_cash_collection():
    entries = [
        {
            "share": 1000,
            "total_payable": 1050,
            "paid_amount": 0,
            "paid_status": "PENDING",
        },
        {
            "share": 1000,
            "total_payable": 2050,
            "paid_amount": 500,
            "paid_status": "PENDING",
        },
    ]

    summary = calculate_month_summary(entries, opening_cash=10000)

    assert summary["total_due"] == 3100
    assert summary["total_collected"] == 500
    assert summary["total_actually_paid"] == 500
    assert summary["closing_cash"] == 10500
