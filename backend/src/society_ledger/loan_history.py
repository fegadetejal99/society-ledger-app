"""Loan portfolio aggregation for formal loan records and legacy ledger balances."""

from __future__ import annotations

from typing import Any


def build_loan_history(
    members: list[dict[str, Any]],
    loan_rows: list[dict[str, Any]],
    ledger_rows: list[dict[str, Any]],
    current_disbursements: dict[int, int],
) -> dict[str, Any]:
    latest_ledger: dict[int, dict[str, Any]] = {}
    first_loan_ledger: dict[int, dict[str, Any]] = {}
    for row in ledger_rows:
        member_id = int(row["member_id"])
        latest_ledger[member_id] = row
        recorded_amount = max(
            int(row["original_loan_amount"] or 0),
            int(row["opening_loan_balance"] or 0),
            int(row["closing_loan_balance"] or 0),
        )
        if recorded_amount > 0 and member_id not in first_loan_ledger:
            first_loan_ledger[member_id] = row

    disbursed_totals: dict[int, int] = {}
    disbursed_counts: dict[int, int] = {}
    requested_counts: dict[int, int] = {}
    history_by_member: dict[int, list[dict[str, Any]]] = {}
    for loan in loan_rows:
        member_id = int(loan["member_id"])
        history_by_member.setdefault(member_id, []).append(loan)
        if loan["status"] in ("APPROVED", "DISBURSED"):
            disbursed_totals[member_id] = disbursed_totals.get(member_id, 0) + int(loan["amount"])
            disbursed_counts[member_id] = disbursed_counts.get(member_id, 0) + 1
        elif loan["status"] == "REQUESTED":
            requested_counts[member_id] = requested_counts.get(member_id, 0) + 1

    borrower_rows = []
    current_balances: dict[int, int] = {}
    for member in members:
        member_id = int(member["id"])
        ledger = latest_ledger.get(member_id, {})
        balance = max(0, int(ledger.get("closing_loan_balance") or 0))
        balance += current_disbursements.get(member_id, 0)
        original_amount = max(
            int(ledger.get("original_loan_amount") or 0),
            int(ledger.get("opening_loan_balance") or 0),
            int(ledger.get("closing_loan_balance") or 0),
        ) + current_disbursements.get(member_id, 0)
        legacy_amount = max(0, original_amount - disbursed_totals.get(member_id, 0))
        loans_taken = disbursed_counts.get(member_id, 0) + int(legacy_amount > 0)
        has_loan_history = (
            loans_taken > 0
            or requested_counts.get(member_id, 0) > 0
            or balance > 0
        )
        if not has_loan_history:
            continue

        status = "ACTIVE" if balance > 0 else (
            "PENDING" if requested_counts.get(member_id, 0) else "CLOSED"
        )
        current_balances[member_id] = balance
        borrower_rows.append({
            "member_id": member_id,
            "sr_no": member["sr_no"],
            "name": member["name"],
            "loans_taken": loans_taken,
            "total_borrowed": legacy_amount + disbursed_totals.get(member_id, 0),
            "current_loan_balance": balance,
            "current_status": status,
        })

        if legacy_amount > 0:
            legacy_month = first_loan_ledger.get(member_id, ledger)
            history_by_member.setdefault(member_id, []).append({
                "id": f"legacy-{member_id}",
                "member_id": member_id,
                "sr_no": member["sr_no"],
                "name": member["name"],
                "amount": legacy_amount,
                "term_months": 0,
                "purpose": "Previously tracked in ledger",
                "status": "LEGACY",
                "year": legacy_month.get("year", 0),
                "month": legacy_month.get("month", 0),
            })

    borrower_by_id = {row["member_id"]: row for row in borrower_rows}
    history = []
    for member_id, rows in history_by_member.items():
        borrower = borrower_by_id.get(member_id)
        if not borrower:
            continue
        for loan in rows:
            history.append({
                "id": loan["id"],
                "member_id": member_id,
                "sr_no": loan["sr_no"],
                "name": loan["name"],
                "amount": int(loan["amount"]),
                "term_months": int(loan["term_months"] or 0),
                "purpose": loan["purpose"] or "",
                "status": loan["status"],
                "year": loan["year"],
                "month": loan["month"],
                "current_status": borrower["current_status"],
                "current_loan_balance": borrower["current_loan_balance"],
            })

    for loan in history:
        borrower = borrower_by_id[loan["member_id"]]
        loan["current_status"] = borrower["current_status"]
        loan["current_loan_balance"] = borrower["current_loan_balance"]
    history.sort(
        key=lambda loan: (int(loan["year"]), int(loan["month"]), int(loan["sr_no"])),
        reverse=True,
    )
    borrower_rows.sort(
        key=lambda borrower: (
            borrower["current_status"] != "ACTIVE",
            int(borrower["sr_no"]),
            borrower["name"].casefold(),
        )
    )
    return {
        "summary": {
            "borrower_count": len(borrower_rows),
            "active_borrowers": sum(row["current_status"] == "ACTIVE" for row in borrower_rows),
            "total_loans_taken": sum(row["loans_taken"] for row in borrower_rows),
            "pending_requests": sum(requested_counts.values()),
            "total_current_outstanding": sum(current_balances.values()),
        },
        "borrowers": borrower_rows,
        "history": history,
    }
