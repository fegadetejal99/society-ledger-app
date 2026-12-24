"""Pure financial calculation helpers for monthly society shares, loans, and cash summary."""

from __future__ import annotations

import math
from datetime import date
from typing import Any, Optional


def _apply_rounding(value: float, rounding: str = "nearest") -> int:
    if rounding == "up":
        return int(math.ceil(value))
    if rounding == "down":
        return int(math.floor(value))
    return int(round(value))


def calculate_monthly_interest(
    opening_loan_balance: float,
    monthly_rate_pct: float = 1.0,
    repaid_amount: float = 0.0,
    interest_basis: str = "opening",
    rounding: str = "nearest",
) -> int:
    """Return monthly interest charged on either opening or closing loan balance.

    Defaults to opening balance at 1% per month, rounded to nearest integer.
    """
    if monthly_rate_pct <= 0:
        return 0
    if interest_basis == "closing":
        principal = max(0.0, opening_loan_balance - max(0.0, repaid_amount))
    else:
        principal = opening_loan_balance
    if principal <= 0:
        return 0
    return _apply_rounding(principal * (monthly_rate_pct / 100.0), rounding)


def calculate_closing_balance(opening_loan_balance: float, repaid_amount: float) -> int:
    """Return remaining loan principal after monthly repayment (never below zero)."""
    return int(max(0, round(opening_loan_balance - max(0, repaid_amount))))


def calculate_days_late(
    payment_date_str: Optional[str], year: int, month: int, due_day: int
) -> int:
    """Return number of days a payment is past the configured monthly due date."""
    if not payment_date_str:
        return 0
    try:
        paid = date.fromisoformat(payment_date_str.strip())
    except ValueError:
        return 0
    # Clamp due_day safely for shorter months (e.g., Feb 28/29)
    import calendar
    last_day = calendar.monthrange(year, month)[1]
    due = date(year, month, min(max(1, int(due_day)), last_day))
    return max(0, (paid - due).days)


def calculate_late_fine(days_late: int, fine_per_day: float = 10.0) -> int:
    """Return total late fine based on days past the due date."""
    if days_late <= 0 or fine_per_day <= 0:
        return 0
    return int(round(days_late * fine_per_day))


def calculate_row_total(
    share: float,
    repaid_amount: float,
    interest: float,
    fine: float,
    opening_due: float = 0.0,
    opening_credit: float = 0.0,
) -> int:
    """Return net total payable for a single member in a given month.

    Formula: max(0, share + repaid + interest + fine + opening_due - opening_credit)
    """
    raw = (
        max(0, share)
        + max(0, repaid_amount)
        + max(0, interest)
        + max(0, fine)
        + max(0, opening_due)
        - max(0, opening_credit)
    )
    return int(max(0, round(raw)))


def calculate_carry_forward(total_payable: float, paid_amount: float) -> tuple[int, int]:
    """Return (closing_credit, closing_due) from payable vs actually paid amount."""
    diff = int(round(paid_amount - total_payable))
    if diff > 0:
        return (diff, 0)
    if diff < 0:
        return (0, abs(diff))
    return (0, 0)


def calculate_rollover_carry_forward(
    entries: list[dict[str, Any]],
    year: int,
    month: int,
    due_day: int,
    fine_per_day: float,
    as_of: Optional[date] = None,
) -> dict[str, Any]:
    """Return each member's next-month balance, including accrued unpaid late fines."""
    cutoff = as_of or date.today()
    days_late = calculate_days_late(cutoff.isoformat(), year, month, due_day)
    accrued_fine = calculate_late_fine(days_late, fine_per_day)
    balances: dict[int, dict[str, int]] = {}
    pending_member_count = 0
    total_due = 0
    additional_fines = 0

    for entry in entries:
        member_id = int(entry["member_id"])
        payable = int(entry.get("total_payable") or 0)
        paid = int(entry.get("paid_amount") or 0)
        calculated_credit, calculated_due = calculate_carry_forward(payable, paid)
        closing_credit = max(calculated_credit, int(entry.get("closing_credit") or 0))
        closing_due = max(calculated_due, int(entry.get("closing_due") or 0))
        extra_fine = (
            max(0, accrued_fine - int(entry.get("fine") or 0))
            if closing_due > 0
            else 0
        )
        closing_due += extra_fine
        balances[member_id] = {
            "closing_credit": closing_credit,
            "closing_due": closing_due,
        }
        if closing_due > 0:
            pending_member_count += 1
            total_due += closing_due
            additional_fines += extra_fine

    return {
        "balances": balances,
        "pending_member_count": pending_member_count,
        "total_due": total_due,
        "additional_fines": additional_fines,
    }


def calculate_next_opening_balance(
    closing_loan_balance: float, new_loan_disbursed: float = 0.0
) -> int:
    """Carry forward loan balance into the next month, adding any new loans disbursed."""
    return int(max(0, round(closing_loan_balance + max(0, new_loan_disbursed))))


def calculate_month_summary(
    entries: list[dict[str, Any]],
    opening_cash: float,
    extra_adjustment: float = 0.0,
    loans_disbursed: float = 0.0,
) -> dict[str, Any]:
    """Compute column totals and society cash reconciliation for a month."""
    total_share_collected = sum(int(e.get("share") or 0) for e in entries)
    total_repaid = sum(int(e.get("repaid_amount") or 0) for e in entries)
    total_interest = sum(int(e.get("interest") or 0) for e in entries)
    total_fine = sum(int(e.get("fine") or 0) for e in entries)
    total_actually_paid = sum(int(e.get("paid_amount") or 0) for e in entries)
    total_collected = total_actually_paid
    total_due = sum(int(e.get("total_payable") or 0) for e in entries)
    total_outstanding_loans = sum(int(e.get("closing_loan_balance") or 0) for e in entries)
    paid_members = sum(1 for e in entries if e.get("paid_status") == "PAID")
    unpaid_members = len(entries) - paid_members

    opening_cash_int = int(round(opening_cash))
    extra_int = int(round(extra_adjustment))
    loans_int = int(round(loans_disbursed))
    total_available = opening_cash_int + total_collected + extra_int
    closing_cash = total_available - loans_int

    return {
        "member_count": len(entries),
        "paid_members": paid_members,
        "unpaid_members": unpaid_members,
        "total_share_collected": total_share_collected,
        "total_repaid": total_repaid,
        "total_interest": total_interest,
        "total_fine": total_fine,
        "total_collected": total_collected,
        "total_actually_paid": total_actually_paid,
        "total_due": total_due,
        "total_outstanding_loans": total_outstanding_loans,
        "opening_cash": opening_cash_int,
        "extra_adjustment": extra_int,
        "total_available": total_available,
        "loans_disbursed": loans_int,
        "closing_cash": closing_cash,
    }
