"""CSV export generation for a month or full archive."""

from __future__ import annotations

import csv
import io
from typing import Any

from society_ledger.db import SocietyDB
from society_ledger.whatsapp import MONTH_NAMES_EN


def build_csv_export(sheet: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "Sr No", "Member Name", "Share", "Loan Amount", "Opening Balance",
        "Repaid Amount", "Balance Loan", "Interest", "Fine", "Total Payable",
        "Total Share", "Status", "Payment Method", "Receipt Number", "Remark",
    ])
    for e in sheet["entries"]:
        writer.writerow([
            e["sr_no"], e["name"], e["share"], e["original_loan_amount"],
            e["opening_loan_balance"], e["repaid_amount"], e["closing_loan_balance"],
            e["interest"], e["fine"], e["total_payable"], e["total_share"],
            e["paid_status"], e["payment_method"], e.get("receipt_no", ""), e["remark"],
        ])
    s = sheet["summary"]
    writer.writerow([])
    writer.writerow(["TOTAL", "", s["total_share_collected"], "", "", s["total_repaid"],
                     s["total_outstanding_loans"], s["total_interest"], s["total_fine"],
                     s["total_due"], "", "", "", "", ""])
    writer.writerow(["Opening Cash", s["opening_cash"]])
    writer.writerow(["Extra Adjustment", s["extra_adjustment"]])
    writer.writerow(["Total Available", s["total_available"]])
    writer.writerow(["Loans Disbursed", s["loans_disbursed"]])
    writer.writerow(["Closing Cash", s["closing_cash"]])
    if sheet["month"].get("actual_closing_cash") is not None and sheet["month"].get("actual_closing_bank") is not None:
        writer.writerow(["Actual Closing Cash", sheet["month"]["actual_closing_cash"]])
        writer.writerow(["Actual Closing Bank", sheet["month"]["actual_closing_bank"]])
        writer.writerow([
            "Reconciliation Difference",
            int(sheet["month"]["actual_closing_cash"]) + int(sheet["month"]["actual_closing_bank"])
            - int(s["closing_cash"]),
        ])
    return buf.getvalue()

def build_all_csv_export(db: SocietyDB) -> str:
    """Export every month's ledger entries (current + back-dated) into a single CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "Year", "Month", "Month Status", "Sr No", "Member Name", "Share",
        "Loan Amount", "Opening Balance", "Repaid Amount", "Balance Loan",
        "Interest", "Fine", "Total Payable", "Total Share", "Status",
        "Payment Method", "Receipt Number", "Remark",
    ])
    months = sorted(db.list_months(), key=lambda x: (x["year"], x["month"]))
    for m in months:
        sheet = db.get_month_sheet(m["id"])
        if not sheet:
            continue
        for e in sheet["entries"]:
            writer.writerow([
                m["year"], MONTH_NAMES_EN[m["month"]], m["status"],
                e["sr_no"], e["name"], e["share"], e["original_loan_amount"],
                e["opening_loan_balance"], e["repaid_amount"], e["closing_loan_balance"],
                e["interest"], e["fine"], e["total_payable"], e["total_share"],
                e["paid_status"], e["payment_method"], e.get("receipt_no", ""), e["remark"],
            ])
    return buf.getvalue()
