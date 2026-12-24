"""Zero-dependency HTTP server and REST API for the society ledger web app."""

from __future__ import annotations

import csv
import io
import json
import re
import secrets
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from society_ledger.db import SocietyDB
from society_ledger.registry import SocietyRegistry

MONTH_NAMES_EN = [
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
MONTH_NAMES_MR = [
    "", "जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून",
    "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर",
]


def normalize_whatsapp_phone(phone: str, default_country_code: str = "91") -> str:
    """Normalize a phone number to international digits-only format for wa.me links."""
    raw = (phone or "").strip()
    if not raw:
        return ""
    digits = re.sub(r"\D+", "", raw)
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) < 7:
        return ""
    cc = re.sub(r"\D+", "", default_country_code or "")
    # 10-digit local number (e.g. India) -> prepend default country code
    if len(digits) == 10 and cc:
        return f"{cc}{digits}"
    # Leading single 0 + 10 digits (e.g. 09876543210) -> strip 0 and prepend country code
    if len(digits) == 11 and digits.startswith("0") and cc:
        return f"{cc}{digits[1:]}"
    return digits


def build_whatsapp_url(message: str, phone: str = "", default_country_code: str = "91") -> str:
    """Build a standard wa.me deep link (works on mobile app and WhatsApp Web)."""
    encoded = quote(message or "", safe="")
    norm = normalize_whatsapp_phone(phone, default_country_code) if phone else ""
    if norm:
        return f"https://wa.me/{norm}?text={encoded}"
    return f"https://wa.me/?text={encoded}"


def _build_member_whatsapp_text(
    entry: dict[str, Any],
    month: dict[str, Any],
    settings: dict[str, Any],
    lang: str = "mr",
) -> str:
    cur = settings.get("currency", "₹")
    name_en = settings.get("society_name", "Community Savings Society")
    name_local = settings.get("society_name_local", "").strip() or name_en
    due_day = settings.get("due_day", "20")
    footer = settings.get(
        "custom_reminder_footer",
        "Please submit your payment before the due date and share confirmation.",
    )
    m_mr = MONTH_NAMES_MR[month["month"]]
    m_en = MONTH_NAMES_EN[month["month"]]
    member_name = entry.get("name", "")
    is_paid = entry.get("paid_status") == "PAID"
    loan_balance = int(entry.get("closing_loan_balance") or 0)
    loan_repayment = int(entry.get("repaid_amount") or 0)

    if lang == "mr":
        lines = [f"*{name_local}*", f"नमस्कार {member_name},"]
        if is_paid:
            paid_amount = int(entry.get("paid_amount") or 0)
            if paid_amount:
                lines.append(f"{m_mr} {month['year']} चा तुमचा *{cur}{paid_amount:,}* चा हप्ता जमा झाला आहे. धन्यवाद!")
            else:
                lines.append(f"{m_mr} {month['year']} चा तुमचा हप्ता जमा झाला आहे. धन्यवाद!")
            if loan_balance:
                lines.append(f"उर्वरित कर्ज: {cur}{loan_balance:,}")
                if not loan_repayment:
                    lines.append("कृपया पुढील हप्त्यासोबत ठरलेली कर्ज परतफेड देखील जमा करा.")
        else:
            lines.append(f"{m_mr} {month['year']} साठी तुमचा बाकी हप्ता तपशील:")
            if entry.get("share"):
                lines.append(f"• मासिक हप्ता: {cur}{entry['share']:,}")
            if entry.get("repaid_amount"):
                lines.append(f"• कर्ज मुद्दल परतफेड: {cur}{entry['repaid_amount']:,}")
            if entry.get("interest"):
                lines.append(f"• व्याज: {cur}{entry['interest']:,}")
            if entry.get("fine"):
                lines.append(f"• दंड: {cur}{entry['fine']:,}")
            if entry.get("opening_credit"):
                lines.append(f"• मागील जमा (-): {cur}{entry['opening_credit']:,}")
            if entry.get("opening_due"):
                lines.append(f"• मागील बाकी (+): {cur}{entry['opening_due']:,}")
            if loan_balance:
                lines.append(f"• उर्वरित कर्ज: {cur}{loan_balance:,}")
            if loan_balance and not loan_repayment:
                lines.append("कृपया या महिन्याच्या हप्त्यासोबत ठरलेली कर्ज परतफेड देखील जमा करा.")
            lines.append(f"\nकृपया *{due_day} {m_mr}* पर्यंत जमा करून पावती पाठवा.")
            if footer:
                lines.append(footer)
        return "\n".join(lines)

    lines = [f"*{name_en}*", f"Hello {member_name},"]
    if is_paid:
        paid_amount = int(entry.get("paid_amount") or 0)
        if paid_amount:
            lines.append(f"We have received your {m_en} {month['year']} payment of *{cur}{paid_amount:,}*. Thank you!")
        else:
            lines.append(f"We have received your {m_en} {month['year']} payment. Thank you!")
        if loan_balance:
            lines.append(f"Remaining Loan: {cur}{loan_balance:,}")
            if not loan_repayment:
                lines.append("Please include your agreed loan repayment with your next payment.")
    else:
        lines.append(f"Here is your {m_en} {month['year']} payment summary:")
        if entry.get("share"):
            lines.append(f"• Monthly Share: {cur}{entry['share']:,}")
        if entry.get("repaid_amount"):
            lines.append(f"• Principal Repaid: {cur}{entry['repaid_amount']:,}")
        if entry.get("interest"):
            lines.append(f"• Interest: {cur}{entry['interest']:,}")
        if entry.get("fine"):
            lines.append(f"• Late Fine: {cur}{entry['fine']:,}")
        if entry.get("opening_credit"):
            lines.append(f"• Prior Credit (-): {cur}{entry['opening_credit']:,}")
        if entry.get("opening_due"):
            lines.append(f"• Prior Due (+): {cur}{entry['opening_due']:,}")
        if loan_balance:
            lines.append(f"• Remaining Loan: {cur}{loan_balance:,}")
        if loan_balance and not loan_repayment:
            lines.append("Please include your agreed loan repayment with this month's payment.")
        lines.append(f"\nDue date: *{due_day} {m_en} {month['year']}*")
        if footer:
            lines.append(footer)
    return "\n".join(lines)


def build_whatsapp_messages(sheet: dict[str, Any]) -> dict[str, Any]:
    month = sheet["month"]
    settings = sheet["settings"]
    summary = sheet["summary"]
    cur = settings.get("currency", "₹")
    name_en = settings.get("society_name", "Community Savings Society")
    name_local = settings.get("society_name_local", "").strip() or name_en
    rate = settings.get("monthly_interest_rate_pct", "1.0")
    country_code = settings.get("whatsapp_country_code", "91")
    footer = settings.get(
        "custom_reminder_footer",
        "Please submit your payment before the due date and share confirmation.",
    )
    m_mr = MONTH_NAMES_MR[month["month"]]
    m_en = MONTH_NAMES_EN[month["month"]]
    due_day = settings.get("due_day", "20")

    unpaid = [e for e in sheet["entries"] if e["paid_status"] != "PAID"]
    unpaid_lines_local = [
        f"{e['sr_no']}. {e['name']}"
        for e in unpaid
    ]
    unpaid_lines_en = [
        f"{e['sr_no']}. {e['name']}"
        for e in unpaid
    ]
    reminder_local = (
        f"*{name_local}*\n"
        f"*{m_mr} {month['year']} हप्ता स्मरणपत्र*\n"
        f"पेमेंटची शेवटची तारीख: *{due_day} {m_mr}*\n\n"
    )
    if unpaid_lines_local:
        reminder_local += "बाकी सभासद:\n" + "\n".join(unpaid_lines_local) + "\n\n"
        reminder_local += footer
    else:
        reminder_local += "सर्व सभासदांचे हप्ते जमा झाले आहेत! धन्यवाद."

    reminder_en = (
        f"*{name_en}*\n"
        f"*{m_en} {month['year']} Payment Reminder*\n"
        f"Due date: *{due_day} {m_en} {month['year']}*\n\n"
    )
    if unpaid_lines_en:
        reminder_en += "Pending members:\n" + "\n".join(unpaid_lines_en) + "\n\n"
        reminder_en += footer
    else:
        reminder_en += "All members have paid for this month. Thank you!"

    summary_en = (
        f"*{name_en} — {m_en} {month['year']} Summary*\n"
        f"• Shares: {cur}{summary['total_share_collected']:,}\n"
        f"• Loan Repaid: {cur}{summary['total_repaid']:,}\n"
        f"• Interest ({rate}%): {cur}{summary['total_interest']:,}\n"
        f"• Fines: {cur}{summary['total_fine']:,}\n"
        f"• Monthly Total: {cur}{summary['total_collected']:,}\n"
    )
    if summary["extra_adjustment"]:
        summary_en += f"• Extra Adjustment: +{cur}{summary['extra_adjustment']:,}\n"
    summary_en += (
        f"• Opening Cash: {cur}{summary['opening_cash']:,}\n"
        f"• Available Total: {cur}{summary['total_available']:,}\n"
        f"• Loans Disbursed: -{cur}{summary['loans_disbursed']:,}\n"
        f"• *Closing Balance: {cur}{summary['closing_cash']:,}*"
    )

    summary_mr = (
        f"*{name_local} — {m_mr} {month['year']} सारांश*\n"
        f"• हप्ते: {cur}{summary['total_share_collected']:,}\n"
        f"• कर्ज परतफेड: {cur}{summary['total_repaid']:,}\n"
        f"• व्याज ({rate}%): {cur}{summary['total_interest']:,}\n"
        f"• दंड: {cur}{summary['total_fine']:,}\n"
        f"• मासिक एकूण जमा: {cur}{summary['total_collected']:,}\n"
    )
    if summary["extra_adjustment"]:
        summary_mr += f"• इतर समायोजन: +{cur}{summary['extra_adjustment']:,}\n"
    summary_mr += (
        f"• मागील शिल्लक: {cur}{summary['opening_cash']:,}\n"
        f"• एकूण उपलब्ध: {cur}{summary['total_available']:,}\n"
        f"• वाटप कर्ज: -{cur}{summary['loans_disbursed']:,}\n"
        f"• *अखेरची शिल्लक: {cur}{summary['closing_cash']:,}*"
    )

    disbursed_loan_amounts: dict[int, int] = {}
    for loan in sheet["loans"]:
        if loan.get("status") in ("APPROVED", "DISBURSED"):
            member_id = int(loan["member_id"])
            disbursed_loan_amounts[member_id] = disbursed_loan_amounts.get(member_id, 0) + int(loan["amount"])

    members_out = []
    for e in sheet["entries"]:
        phone = str(e.get("phone") or "").strip()
        norm_phone = normalize_whatsapp_phone(phone, country_code)
        message_entry = {
            **e,
            "closing_loan_balance": int(e.get("closing_loan_balance") or 0)
            + disbursed_loan_amounts.get(int(e["member_id"]), 0),
        }
        msg_mr = _build_member_whatsapp_text(message_entry, month, settings, lang="mr")
        msg_en = _build_member_whatsapp_text(message_entry, month, settings, lang="en")
        members_out.append({
            "member_id": e["member_id"],
            "sr_no": e["sr_no"],
            "name": e["name"],
            "phone": phone,
            "normalized_phone": norm_phone,
            "paid_status": e["paid_status"],
            "total_payable": e["total_payable"],
            "message_mr": msg_mr,
            "message_en": msg_en,
            "wa_url_mr": build_whatsapp_url(msg_mr, norm_phone, country_code) if norm_phone else "",
            "wa_url_en": build_whatsapp_url(msg_en, norm_phone, country_code) if norm_phone else "",
        })

    return {
        "country_code": country_code,
        "reminder_mr": reminder_local,
        "reminder_en": reminder_en,
        "summary_en": summary_en,
        "summary_mr": summary_mr,
        "reminder_group_url_mr": build_whatsapp_url(reminder_local),
        "reminder_group_url_en": build_whatsapp_url(reminder_en),
        "summary_group_url_en": build_whatsapp_url(summary_en),
        "summary_group_url_mr": build_whatsapp_url(summary_mr),
        "members": members_out,
    }


def build_csv_export(sheet: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "Sr No", "Member Name", "Share", "Loan Amount", "Opening Balance",
        "Repaid Amount", "Balance Loan", "Interest", "Fine", "Total Payable",
        "Total Share", "Status", "Payment Method", "Remark",
    ])
    for e in sheet["entries"]:
        writer.writerow([
            e["sr_no"], e["name"], e["share"], e["original_loan_amount"],
            e["opening_loan_balance"], e["repaid_amount"], e["closing_loan_balance"],
            e["interest"], e["fine"], e["total_payable"], e["total_share"],
            e["paid_status"], e["payment_method"], e["remark"],
        ])
    s = sheet["summary"]
    writer.writerow([])
    writer.writerow(["TOTAL", "", s["total_share_collected"], "", "", s["total_repaid"],
                     s["total_outstanding_loans"], s["total_interest"], s["total_fine"],
                     s["total_collected"], "", "", "", ""])
    writer.writerow(["Opening Cash", s["opening_cash"]])
    writer.writerow(["Extra Adjustment", s["extra_adjustment"]])
    writer.writerow(["Total Available", s["total_available"]])
    writer.writerow(["Loans Disbursed", s["loans_disbursed"]])
    writer.writerow(["Closing Cash", s["closing_cash"]])
    return buf.getvalue()


def _html_escape(value: Any) -> str:
    s = "" if value is None else str(value)
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def build_report_html(sheet: dict[str, Any], auto_print: bool = False) -> str:
    """Render a compact, single-page A4 printable/shareable report (supports Unicode/Devanagari)."""
    m = sheet["month"]
    s = sheet["settings"]
    summary = sheet["summary"]
    cur = s.get("currency", "₹")
    name = s.get("society_name", "Community Savings Society")
    name_local = s.get("society_name_local", "").strip()
    display_title = f"{name} ({name_local})" if name_local else name
    month_label = f"{MONTH_NAMES_EN[m['month']]} {m['year']}"
    rate = s.get("monthly_interest_rate_pct", "1.0")
    basis = s.get("interest_basis", "opening")
    fine_rate = s.get("fine_per_day", "10")

    def money(v: Any) -> str:
        return f"{cur}{int(v or 0):,}"

    entry_rows = []
    for e in sheet["entries"]:
        status_cls = "paid" if e["paid_status"] == "PAID" else "pending"
        entry_rows.append(
            f"<tr>"
            f"<td class='l'>{e['sr_no']}</td>"
            f"<td class='l name'>{_html_escape(e['name'])}</td>"
            f"<td>{money(e['share']) if e['share'] else '—'}</td>"
            f"<td>{money(e['original_loan_amount']) if e['original_loan_amount'] else '—'}</td>"
            f"<td>{money(e['opening_loan_balance']) if e['opening_loan_balance'] else '—'}</td>"
            f"<td>{money(e['repaid_amount']) if e['repaid_amount'] else '—'}</td>"
            f"<td><strong>{money(e['closing_loan_balance']) if e['closing_loan_balance'] else '—'}</strong></td>"
            f"<td>{money(e['interest']) if e['interest'] else '—'}</td>"
            f"<td>{money(e['fine']) if e['fine'] else '—'}</td>"
            f"<td><strong>{money(e['total_payable']) if e['total_payable'] else '—'}</strong></td>"
            f"<td>{money(e['total_share']) if e['total_share'] else '—'}</td>"
            f"<td class='{status_cls}'>{_html_escape(e['paid_status'])}</td>"
            f"<td class='l remark'>{_html_escape(e['remark'])}</td>"
            f"</tr>"
        )

    loan_rows = []
    for l in sheet["loans"]:
        term = f"{l['term_months']} mo" if l["term_months"] else "Flexible"
        loan_rows.append(
            f"<tr>"
            f"<td class='l'>{l['sr_no']}</td>"
            f"<td class='l'>{_html_escape(l['member_name'])}</td>"
            f"<td><strong>{money(l['amount'])}</strong></td>"
            f"<td>{term}</td>"
            f"<td class='l'>{_html_escape(l['purpose'] or '—')}</td>"
            f"<td>{_html_escape(l['status'])}</td>"
            f"</tr>"
        )
    loans_section = (
        f"<div class='sub-box'><h3>Loans ({len(sheet['loans'])})</h3>"
        f"<div class='table-scroll'><table><thead><tr><th class='l'>Sr</th><th class='l'>Member</th><th>Amount</th><th>Term</th><th class='l'>Purpose</th><th>Status</th></tr></thead>"
        f"<tbody>{''.join(loan_rows)}</tbody></table></div></div>"
        if loan_rows
        else "<div class='sub-box'><h3>Loans</h3><div style='color:#666;font-size:11px;'>No loans recorded this month.</div></div>"
    )

    extra_note = f" ({_html_escape(m['extra_note'])})" if m.get("extra_note") else ""
    auto_print_js = "window.addEventListener('load', () => setTimeout(() => window.print(), 250));" if auto_print else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{_html_escape(display_title)} — {month_label} Report</title>
  <style>
    @page {{ size: A4 portrait; margin: 8mm; }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Devanagari", Roboto, sans-serif;
      color: #111827;
      background: #f3f4f6;
      font-size: 11px;
    }}
    .toolbar {{
      background: #14532d;
      color: #fff;
      padding: 8px 16px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }}
    .toolbar a, .toolbar button {{
      font-family: inherit;
      font-size: 12px;
      font-weight: 600;
      border-radius: 6px;
      padding: 6px 12px;
      border: 1px solid rgba(255,255,255,0.35);
      background: rgba(255,255,255,0.16);
      color: #fff;
      text-decoration: none;
      cursor: pointer;
    }}
    .toolbar button.primary {{ background: #fff; color: #14532d; border-color: #fff; }}
    .page {{
      max-width: 210mm;
      margin: 12px auto;
      background: #fff;
      padding: 12px 14px;
      box-shadow: 0 2px 10px rgba(0,0,0,0.08);
      border-radius: 6px;
    }}
    .report-header {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      border-bottom: 2px solid #14532d;
      padding-bottom: 5px;
      margin-bottom: 8px;
    }}
    .report-header h1 {{ margin: 0; font-size: 16px; color: #14532d; }}
    .report-header .meta {{ font-size: 10px; color: #374151; text-align: right; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 9.5px; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 2.5px 4px; text-align: right; white-space: nowrap; }}
    th {{ background: #e8f3ec; color: #14532d; font-weight: 700; font-size: 9px; }}
    th.l, td.l {{ text-align: left; }}
    td.name {{ font-weight: 600; }}
    td.remark {{ max-width: 110px; overflow: hidden; text-overflow: ellipsis; }}
    td.paid {{ color: #15803d; font-weight: 700; text-align: center; }}
    td.pending {{ color: #b45309; font-weight: 700; text-align: center; }}
    tr:nth-child(even) td {{ background: #f9fafb; }}
    tr.totals td {{ background: #e8f3ec; font-weight: 800; border-top: 2px solid #14532d; }}
    .bottom-grid {{ display: grid; grid-template-columns: 1fr 1.25fr; gap: 10px; margin-top: 10px; }}
    .sub-box {{ border: 1px solid #cbd5e1; border-radius: 4px; padding: 7px 9px; }}
    .sub-box h3 {{ margin: 0 0 5px; font-size: 11px; color: #14532d; border-bottom: 1px solid #e2e8f0; padding-bottom: 3px; }}
    .rrow {{ display: flex; justify-content: space-between; padding: 2px 0; font-size: 10px; border-bottom: 1px dashed #e2e8f0; }}
    .rrow.final {{ border-bottom: none; border-top: 1.5px solid #14532d; font-weight: 800; font-size: 11.5px; color: #14532d; padding-top: 4px; margin-top: 2px; }}
    .foot {{ margin-top: 8px; font-size: 9px; color: #6b7280; display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }}
    .table-scroll {{ width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }}
    @media screen and (max-width: 680px) {{
      .toolbar {{ padding: 10px 12px; }}
      .page {{ margin: 8px; padding: 10px; }}
      .report-header {{ flex-direction: column; gap: 4px; }}
      .report-header .meta {{ text-align: left; }}
      .bottom-grid {{ grid-template-columns: 1fr; }}
      .foot {{ flex-direction: column; }}
    }}
    @media print {{
      body {{ background: #fff; }}
      .toolbar {{ display: none !important; }}
      .page {{ max-width: none; margin: 0; padding: 0; box-shadow: none; border-radius: 0; }}
      .table-scroll {{ overflow: visible; }}
    }}
  </style>
</head>
<body>
  <div class="toolbar">
    <div><strong>Shareable A4 Report</strong> · {month_label}</div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;">
      <button onclick="if (window.opener) window.close(); else history.back();">← Close</button>
      <button onclick="shareReport()">Share</button>
      <a href="/api/months/{m['id']}/export">Download CSV</a>
      <button class="primary" onclick="window.print()">Save / Export PDF</button>
    </div>
  </div>

  <div class="page">
    <div class="report-header">
      <h1>{_html_escape(display_title)}</h1>
      <div class="meta">
        <strong>{month_label}</strong> · Meeting Date: {_html_escape(m['meeting_date'])} · Status: {_html_escape(m['status'])}<br />
        Interest: {rate}%/mo ({_html_escape(basis)} balance) · Late Fine: {_html_escape(cur)}{_html_escape(fine_rate)}/day
      </div>
    </div>

    <div class="table-scroll">
    <table>
      <thead>
        <tr>
          <th class="l">Sr</th><th class="l">Member Name</th><th>Share</th><th>Orig. Loan</th>
          <th>Open Bal</th><th>Repaid</th><th>Bal Loan</th><th>Interest</th>
          <th>Fine</th><th>Total</th><th>Total Share</th><th>Status</th><th class="l">Remark</th>
        </tr>
      </thead>
      <tbody>
        {''.join(entry_rows)}
        <tr class="totals">
          <td class="l" colspan="2">TOTAL ({summary['member_count']})</td>
          <td>{money(summary['total_share_collected'])}</td>
          <td>—</td><td>—</td>
          <td>{money(summary['total_repaid'])}</td>
          <td>{money(summary['total_outstanding_loans'])}</td>
          <td>{money(summary['total_interest'])}</td>
          <td>{money(summary['total_fine'])}</td>
          <td>{money(summary['total_collected'])}</td>
          <td>—</td>
          <td style="text-align:center;">{summary['paid_members']}/{summary['member_count']}</td>
          <td></td>
        </tr>
      </tbody>
    </table>
    </div>

    <div class="bottom-grid">
      <div class="sub-box">
        <h3>Cash Reconciliation</h3>
        <div class="rrow"><span>Opening Cash</span><span>{money(summary['opening_cash'])}</span></div>
        <div class="rrow"><span>+ Monthly Collection</span><span>{money(summary['total_collected'])}</span></div>
        <div class="rrow"><span>+ Extra Adjustment{extra_note}</span><span>{money(summary['extra_adjustment'])}</span></div>
        <div class="rrow"><span>= Total Available</span><span><strong>{money(summary['total_available'])}</strong></span></div>
        <div class="rrow"><span>− Loans Disbursed</span><span>{money(summary['loans_disbursed'])}</span></div>
        <div class="rrow final"><span>= Closing Cash Balance</span><span>{money(summary['closing_cash'])}</span></div>
      </div>
      {loans_section}
    </div>

    <div class="foot">
      <span>Paid: {summary['paid_members']} · Pending: {summary['unpaid_members']}</span>
      <span>Tip: Click "Save / Export PDF" and choose "Save as PDF" to share via WhatsApp/Email.</span>
    </div>
  </div>

  <script>
    async function shareReport() {{
      const url = window.location.href.split('?')[0];
      const title = document.title;
      if (navigator.share) {{
        try {{ await navigator.share({{ title, url }}); return; }} catch (e) {{}}
      }}
      if (navigator.clipboard) {{
        await navigator.clipboard.writeText(url);
        alert("Report link copied! You can also click 'Save / Export PDF' to share the PDF file.");
      }}
    }}
    {auto_print_js}
  </script>
</body>
</html>"""


def build_all_csv_export(db: SocietyDB) -> str:
    """Export every month's ledger entries (current + back-dated) into a single CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "Year", "Month", "Month Status", "Sr No", "Member Name", "Share",
        "Loan Amount", "Opening Balance", "Repaid Amount", "Balance Loan",
        "Interest", "Fine", "Total Payable", "Total Share", "Status",
        "Payment Method", "Remark",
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
                e["paid_status"], e["payment_method"], e["remark"],
            ])
    return buf.getvalue()


def build_all_reports_html(db: SocietyDB, auto_print: bool = False) -> str:
    """Render all months (current + back-dated) as one multi-page A4 printable/shareable report."""
    months = sorted(db.list_months(), key=lambda x: (x["year"], x["month"]))
    sections = []
    for idx, m in enumerate(months):
        sheet = db.get_month_sheet(m["id"])
        if not sheet:
            continue
        single = build_report_html(sheet, auto_print=False)
        start = single.find('<div class="page">')
        end = single.rfind("</div>\n\n  <script>")
        if start != -1 and end != -1:
            page_block = single[start:end]
            cls = "page page-break" if idx < len(months) - 1 else "page"
            page_block = page_block.replace('<div class="page">', f'<div class="{cls}">', 1)
            sections.append(page_block)

    auto_print_js = "window.addEventListener('load', () => setTimeout(() => window.print(), 250));" if auto_print else ""
    settings = db.get_settings()
    title = _html_escape(settings.get("society_name", "Community Savings Society"))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} — Complete Archive Report</title>
  <style>
    @page {{ size: A4 portrait; margin: 8mm; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Devanagari", Roboto, sans-serif; color: #111827; background: #f3f4f6; font-size: 11px; }}
    .toolbar {{ background: #14532d; color: #fff; padding: 8px 16px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }}
    .toolbar a, .toolbar button {{ font-family: inherit; font-size: 12px; font-weight: 600; border-radius: 6px; padding: 6px 12px; border: 1px solid rgba(255,255,255,0.35); background: rgba(255,255,255,0.16); color: #fff; text-decoration: none; cursor: pointer; }}
    .toolbar button.primary {{ background: #fff; color: #14532d; border-color: #fff; }}
    .page {{ max-width: 210mm; margin: 12px auto; background: #fff; padding: 12px 14px; box-shadow: 0 2px 10px rgba(0,0,0,0.08); border-radius: 6px; }}
    .report-header {{ display: flex; justify-content: space-between; align-items: baseline; border-bottom: 2px solid #14532d; padding-bottom: 5px; margin-bottom: 8px; }}
    .report-header h1 {{ margin: 0; font-size: 16px; color: #14532d; }}
    .report-header .meta {{ font-size: 10px; color: #374151; text-align: right; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 9.5px; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 2.5px 4px; text-align: right; white-space: nowrap; }}
    th {{ background: #e8f3ec; color: #14532d; font-weight: 700; font-size: 9px; }}
    th.l, td.l {{ text-align: left; }}
    td.name {{ font-weight: 600; }}
    td.remark {{ max-width: 110px; overflow: hidden; text-overflow: ellipsis; }}
    td.paid {{ color: #15803d; font-weight: 700; text-align: center; }}
    td.pending {{ color: #b45309; font-weight: 700; text-align: center; }}
    tr:nth-child(even) td {{ background: #f9fafb; }}
    tr.totals td {{ background: #e8f3ec; font-weight: 800; border-top: 2px solid #14532d; }}
    .bottom-grid {{ display: grid; grid-template-columns: 1fr 1.25fr; gap: 10px; margin-top: 10px; }}
    .sub-box {{ border: 1px solid #cbd5e1; border-radius: 4px; padding: 7px 9px; }}
    .sub-box h3 {{ margin: 0 0 5px; font-size: 11px; color: #14532d; border-bottom: 1px solid #e2e8f0; padding-bottom: 3px; }}
    .rrow {{ display: flex; justify-content: space-between; padding: 2px 0; font-size: 10px; border-bottom: 1px dashed #e2e8f0; }}
    .rrow.final {{ border-bottom: none; border-top: 1.5px solid #14532d; font-weight: 800; font-size: 11.5px; color: #14532d; padding-top: 4px; margin-top: 2px; }}
    .foot {{ margin-top: 8px; font-size: 9px; color: #6b7280; display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }}
    .table-scroll {{ width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }}
    @media screen and (max-width: 680px) {{
      .toolbar {{ padding: 10px 12px; }}
      .page {{ margin: 8px; padding: 10px; }}
      .report-header {{ flex-direction: column; gap: 4px; }}
      .report-header .meta {{ text-align: left; }}
      .bottom-grid {{ grid-template-columns: 1fr; }}
      .foot {{ flex-direction: column; }}
    }}
    @media print {{
      body {{ background: #fff; }}
      .toolbar {{ display: none !important; }}
      .page {{ max-width: none; margin: 0; padding: 0; box-shadow: none; border-radius: 0; }}
      .page-break {{ page-break-after: always; }}
      .table-scroll {{ overflow: visible; }}
    }}
  </style>
</head>
<body>
  <div class="toolbar">
    <div><strong>Complete Archive Report</strong> · {len(sections)} month(s)</div>
    <div style="display:flex;gap:6px;">
      <button onclick="if (window.opener) window.close(); else history.back();">← Close</button>
      <a href="/api/export/all.csv">Download All CSV</a>
      <button class="primary" onclick="window.print()">Save / Export All PDF</button>
    </div>
  </div>
  {''.join(sections) if sections else '<div class="page">No months available yet.</div>'}
  <script>{auto_print_js}</script>
</body>
</html>"""


def make_handler(registry: SocietyRegistry, cors_origin: str = "*"):
    sessions_by_society: dict[str, set[str]] = {}
    sessions_lock = threading.Lock()

    class LedgerHandler(BaseHTTPRequestHandler):
        def _send_cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", cors_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Treasurer-Token, X-Society-Id")

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._send_cors_headers()
            self.end_headers()

        def _resolve_society(self) -> tuple[str, SocietyDB]:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            raw_id = (
                self.headers.get("X-Society-Id")
                or query.get("society", ["default"])[0]
                or "default"
            )
            return registry.get(raw_id)

        def _sessions(self, sid: str) -> set[str]:
            with sessions_lock:
                return sessions_by_society.setdefault(sid, set())

        def _is_unlocked(self, sid: str, db: SocietyDB) -> bool:
            if not db.has_pin():
                return True
            token = self.headers.get("X-Treasurer-Token", "")
            with sessions_lock:
                return token in sessions_by_society.get(sid, set())

        def _require_treasurer(self, sid: str, db: SocietyDB) -> bool:
            if self._is_unlocked(sid, db):
                return True
            self._send_json(403, {"error": "Read-only mode. Unlock with Treasurer PIN to edit."})
            return False
        def _send_json(self, code: int, payload: Any) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self._send_cors_headers()
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_text(self, code: int, text: str, content_type: str, filename: str = "") -> None:
            raw = text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self._send_cors_headers()
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length == 0:
                return {}
            body = self.rfile.read(length).decode("utf-8")
            return json.loads(body)

        def _route_parts(self) -> list[str]:
            parsed = urlparse(self.path)
            return [p for p in parsed.path.split("/") if p]

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            parts = self._route_parts()

            if path == "/api/societies":
                self._send_json(200, registry.list_societies())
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
                            "/api/members",
                            "/api/loans/history",
                            "/api/months",
                            "/api/backups",
                            "/api/export/all.csv",
                            "/report/<month_id>",
                            "/report/all",
                        ],
                    },
                )
                return

            if len(parts) == 2 and parts[0] == "report":
                query = parse_qs(parsed.query)
                auto_print = query.get("print", ["0"])[0] == "1"
                if parts[1] == "all":
                    self._send_text(200, build_all_reports_html(db, auto_print=auto_print), "text/html; charset=utf-8")
                    return
                sheet = db.get_month_sheet(int(parts[1]))
                if not sheet:
                    self._send_text(404, "<h1>Report not found</h1>", "text/html; charset=utf-8")
                    return
                self._send_text(200, build_report_html(sheet, auto_print=auto_print), "text/html; charset=utf-8")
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

            if path == "/api/settings":
                self._send_json(200, db.get_settings())
                return

            if path == "/api/members":
                self._send_json(200, db.list_members())
                return

            if path == "/api/loans/history":
                self._send_json(200, db.get_loan_history())
                return

            if len(parts) == 4 and parts[:2] == ["api", "members"] and parts[3] == "history":
                history = db.get_member_history(int(parts[2]))
                if not history:
                    self._send_json(404, {"error": "Member not found"})
                    return
                self._send_json(200, history)
                return

            if path == "/api/months/next-defaults":
                all_months = db.list_months()
                settings = db.get_settings()
                meeting_day = settings.get("default_meeting_day", "21")
                if not all_months:
                    self._send_json(200, {
                        "year": 2026, "month": 1, "opening_cash": 0,
                        "meeting_date": meeting_day, "source": None,
                    })
                    return
                latest = all_months[0]
                ny = latest["year"] + 1 if latest["month"] == 12 else latest["year"]
                nm = 1 if latest["month"] == 12 else latest["month"] + 1
                prev_sheet = db.get_month_sheet(latest["id"])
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
                self._send_json(200, sheet)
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

        def do_POST(self) -> None:
            parts = self._route_parts()
            try:
                body = self._read_json()

                # Multi-society creation lives outside any single society scope
                if parts == ["api", "societies"]:
                    created = registry.create_society(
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
                    with sessions_lock:
                        sessions.add(token)
                    self._send_json(200, {"unlocked": True, "pin_enabled": True, "token": token})
                    return

                if parts == ["api", "auth", "lock"]:
                    token = self.headers.get("X-Treasurer-Token", "")
                    with sessions_lock:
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
                    with sessions_lock:
                        sessions.clear()
                    new_token = ""
                    if new_pin:
                        new_token = secrets.token_urlsafe(24)
                        with sessions_lock:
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
                    next_sheet = db.rollover_to_next_month(int(parts[2]))
                    self._send_json(201, next_sheet)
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
                    updated = db.update_member(int(parts[2]), body)
                    self._send_json(200 if updated else 404, updated or {"error": "Not found"})
                    return

                if len(parts) == 3 and parts[:2] == ["api", "months"]:
                    updated = db.update_month(int(parts[2]), body)
                    self._send_json(200 if updated else 404, updated or {"error": "Not found"})
                    return

                if len(parts) == 3 and parts[:2] == ["api", "loans"]:
                    updated = db.update_loan(int(parts[2]), body)
                    self._send_json(200 if updated else 404, updated or {"error": "Not found"})
                    return

                self._send_json(404, {"error": "Not found"})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})

        def do_DELETE(self) -> None:
            parts = self._route_parts()
            if len(parts) == 3 and parts[:2] == ["api", "societies"]:
                try:
                    ok = registry.delete_society(unquote(parts[2]))
                    self._send_json(200 if ok else 404, {"deleted": ok})
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            try:
                sid, db = self._resolve_society()
            except (ValueError, FileNotFoundError) as exc:
                self._send_json(404, {"error": str(exc)})
                return
            if not self._require_treasurer(sid, db):
                return
            if len(parts) == 3 and parts[:2] == ["api", "loans"]:
                ok = db.delete_loan(int(parts[2]))
                self._send_json(200 if ok else 404, {"deleted": ok})
                return
            if len(parts) == 3 and parts[:2] == ["api", "backups"]:
                try:
                    ok = db.delete_backup(unquote(parts[2]))
                    self._send_json(200 if ok else 404, {"deleted": ok})
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            self._send_json(404, {"error": "Not found"})

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    return LedgerHandler


def start_auto_backup_scheduler(registry: SocietyRegistry, check_interval_seconds: float = 60.0) -> None:
    """Background daemon that periodically runs scheduled auto-backups for every society."""
    import time

    def _loop() -> None:
        while True:
            try:
                for info in registry.list_societies():
                    try:
                        _, db = registry.get(info["id"])
                        db.maybe_run_auto_backup()
                    except Exception:
                        pass
            except Exception:
                pass
            time.sleep(check_interval_seconds)

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()


def create_server(
    db_path: str | Path,
    host: str = "127.0.0.1",
    port: int = 8080,
    cors_origin: str = "*",
    enable_auto_backup: bool = True,
) -> ThreadingHTTPServer:
    registry = SocietyRegistry(db_path)
    if enable_auto_backup:
        start_auto_backup_scheduler(registry)
    return ThreadingHTTPServer((host, port), make_handler(registry, cors_origin=cors_origin))
