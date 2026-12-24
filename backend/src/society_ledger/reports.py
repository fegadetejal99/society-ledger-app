"""Printable HTML reports for individual months and full archives."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from society_ledger.db import SocietyDB
from society_ledger.upi import build_upi_uri, is_upi_configured, render_qr_svg
from society_ledger.whatsapp import MONTH_NAMES_EN


def _html_escape(value: Any) -> str:
    s = "" if value is None else str(value)
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )

def build_report_html(sheet: dict[str, Any], auto_print: bool = False, society_id: str = "default") -> str:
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
            f"<td class='c'><span class='badge {status_cls}'>{_html_escape(e['paid_status'])}</span></td>"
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
    actual_balance_line = ""
    if m.get("actual_closing_cash") is not None and m.get("actual_closing_bank") is not None:
        actual_total = int(m["actual_closing_cash"]) + int(m["actual_closing_bank"])
        variance = actual_total - int(summary["closing_cash"])
        actual_balance_line = (
            f"<div class='rrow'><span>Actual cash + bank</span><span>{money(actual_total)}</span></div>"
            f"<div class='rrow'><span>Difference vs ledger</span><span>{money(variance)}</span></div>"
            f"<div class='rrow'><span>Reconciliation note</span><span>{_html_escape(m.get('reconciliation_note') or '—')}</span></div>"
        )
    auto_print_js = "window.addEventListener('load', () => setTimeout(() => window.print(), 250));" if auto_print else ""

    upi_report_box = ""
    if is_upi_configured(s):
        rep_uri = build_upi_uri(s, amount=None, note=f"{MONTH_NAMES_EN[m['month']][:3]} {m['year']}")
        if rep_uri:
            rep_svg = render_qr_svg(rep_uri, size=104)
            payee_lbl = _html_escape(s.get("upi_payee_name") or name)
            upi_id_lbl = _html_escape(s.get("upi_id", ""))
            upi_report_box = (
                f"<div class='upi-strip'>"
                f"<div class='upi-qr'>{rep_svg}</div>"
                f"<div class='upi-meta'>"
                f"<div class='upi-title'>Pay via UPI</div>"
                f"<div class='upi-payee'>{payee_lbl}</div>"
                f"<div class='upi-id'>{upi_id_lbl}</div>"
                f"<a class='upi-btn' href='{_html_escape(rep_uri)}'>Open UPI App</a>"
                f"</div>"
                f"</div>"
            )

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
      color: #0f172a;
      background: #f1f5f9;
      font-size: 13px;
      line-height: 1.45;
      font-variant-numeric: tabular-nums;
    }}
    .toolbar {{
      position: sticky;
      top: 0;
      z-index: 20;
      background: #0f766e;
      color: #fff;
      padding: 12px clamp(14px, 2.5vw, 32px);
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      box-shadow: 0 2px 10px rgba(15, 23, 42, 0.12);
    }}
    .toolbar-actions {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }}
    .toolbar a, .toolbar button {{
      font-family: inherit;
      font-size: 13px;
      font-weight: 600;
      border-radius: 8px;
      padding: 8px 14px;
      border: 1px solid rgba(255,255,255,0.32);
      background: rgba(255,255,255,0.14);
      color: #fff;
      text-decoration: none;
      cursor: pointer;
      white-space: nowrap;
    }}
    .toolbar a:hover, .toolbar button:hover {{ background: rgba(255,255,255,0.24); }}
    .toolbar button.primary {{ background: #fff; color: #0f766e; border-color: #fff; }}
    .page {{
      width: calc(100% - clamp(20px, 4vw, 64px));
      max-width: 1520px;
      margin: 20px auto;
      background: #fff;
      padding: clamp(16px, 2.5vw, 28px);
      box-shadow: 0 4px 20px rgba(15, 23, 42, 0.06);
      border: 1px solid #e2e8f0;
      border-radius: 14px;
    }}
    .report-header {{
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
      gap: 12px;
      border-bottom: 2px solid #0f766e;
      padding-bottom: 12px;
      margin-bottom: 16px;
    }}
    .report-header h1 {{ margin: 0; font-size: clamp(18px, 2vw, 24px); color: #0f766e; letter-spacing: -0.02em; }}
    .report-header .meta {{ font-size: 12.5px; color: #475569; text-align: right; line-height: 1.5; }}
    .kpi-strip {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }}
    .kpi-tile {{
      border: 1px solid #e2e8f0;
      background: #f8fafc;
      border-radius: 10px;
      padding: 12px 14px;
    }}
    .kpi-tile.primary {{
      background: #ecfdf5;
      border-color: #99f6e4;
    }}
    .kpi-tile .lbl {{ font-size: 11.5px; color: #64748b; font-weight: 600; }}
    .kpi-tile .val {{ font-size: clamp(16px, 1.8vw, 22px); font-weight: 700; color: #0f172a; margin-top: 2px; }}
    .kpi-tile.primary .val {{ color: #0f766e; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
    th, td {{ border: 1px solid #e2e8f0; padding: 8px 10px; text-align: right; white-space: nowrap; }}
    th {{ background: #f0fdfa; color: #115e59; font-weight: 700; font-size: 11.5px; border-bottom: 2px solid #99f6e4; }}
    th.l, td.l {{ text-align: left; }}
    th.c, td.c {{ text-align: center; }}
    td.name {{ font-weight: 600; }}
    td.remark {{ max-width: 180px; overflow: hidden; text-overflow: ellipsis; color: #475569; }}
    .badge {{
      display: inline-block;
      padding: 2px 9px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.02em;
    }}
    .badge.paid {{ background: #dcfce7; color: #15803d; }}
    .badge.pending {{ background: #fef3c7; color: #b45309; }}
    tr:nth-child(even) td {{ background: #f8fafc; }}
    tr.totals td {{ background: #f0fdfa; font-weight: 800; border-top: 2px solid #0f766e; color: #115e59; }}
    .bottom-grid {{ display: grid; grid-template-columns: 1fr 1.35fr; gap: 16px; margin-top: 18px; }}
    .sub-box {{ border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 16px; background: #fff; }}
    .sub-box h3 {{ margin: 0 0 10px; font-size: 14px; color: #0f766e; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; }}
    .rrow {{ display: flex; justify-content: space-between; gap: 12px; padding: 6px 0; font-size: 13px; border-bottom: 1px dashed #e2e8f0; }}
    .rrow.final {{ border-bottom: none; border-top: 2px solid #0f766e; font-weight: 800; font-size: 15px; color: #0f766e; padding-top: 9px; margin-top: 4px; }}
    .foot {{ margin-top: 14px; padding-top: 10px; border-top: 1px solid #e2e8f0; font-size: 11.5px; color: #64748b; display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }}
    .upi-strip {{ margin-top: 14px; border: 1px solid #99f6e4; background: #f0fdfa; border-radius: 10px; padding: 10px 14px; display: inline-flex; align-items: center; gap: 14px; }}
    .upi-qr svg {{ display: block; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; }}
    .upi-title {{ font-size: 12px; font-weight: 700; color: #0f766e; text-transform: uppercase; letter-spacing: 0.05em; }}
    .upi-payee {{ font-size: 13px; font-weight: 700; color: #0f172a; margin-top: 2px; }}
    .upi-id {{ font-size: 12.5px; color: #334155; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; margin-top: 2px; }}
    .upi-btn {{ display: inline-block; margin-top: 6px; padding: 5px 10px; border-radius: 6px; background: #0f766e; color: #fff; text-decoration: none; font-size: 11.5px; font-weight: 600; }}
    .table-scroll {{ width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }}
    @media screen and (max-width: 900px) {{
      .kpi-strip {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .bottom-grid {{ grid-template-columns: 1fr; }}
    }}
    @media screen and (max-width: 680px) {{
      .toolbar {{ padding: 10px 12px; }}
      .page {{ width: calc(100% - 16px); margin: 10px auto; padding: 14px; border-radius: 10px; }}
      .report-header {{ flex-direction: column; align-items: flex-start; gap: 4px; }}
      .report-header .meta {{ text-align: left; }}
      .foot {{ flex-direction: column; }}
    }}
    @media print {{
      body {{ background: #fff; font-size: 10px; }}
      .toolbar {{ display: none !important; }}
      .page {{ width: 100%; max-width: none; margin: 0; padding: 0; box-shadow: none; border: none; border-radius: 0; }}
      .report-header {{ padding-bottom: 5px; margin-bottom: 8px; }}
      .report-header h1 {{ font-size: 16px; }}
      .report-header .meta {{ font-size: 9.5px; }}
      .kpi-strip {{ gap: 6px; margin-bottom: 8px; }}
      .kpi-tile {{ padding: 5px 8px; border-radius: 4px; }}
      .kpi-tile .lbl {{ font-size: 8.5px; }}
      .kpi-tile .val {{ font-size: 12px; }}
      table {{ font-size: 8.5px; }}
      th, td {{ padding: 2.5px 4px; border-color: #cbd5e1; }}
      .badge {{ padding: 0 4px; font-size: 7.5px; }}
      td.remark {{ max-width: 95px; }}
      .bottom-grid {{ gap: 8px; margin-top: 8px; grid-template-columns: 1fr 1.25fr; }}
      .sub-box {{ padding: 7px 9px; border-radius: 4px; }}
      .sub-box h3 {{ font-size: 10px; margin-bottom: 4px; padding-bottom: 2px; }}
      .rrow {{ font-size: 9.5px; padding: 2px 0; }}
      .rrow.final {{ font-size: 11px; padding-top: 4px; }}
      .foot {{ font-size: 8.5px; margin-top: 6px; padding-top: 4px; }}
      .upi-btn {{ display: none !important; }}
      .upi-strip {{ padding: 6px 8px; margin-top: 8px; gap: 8px; }}
      .upi-qr svg {{ width: 72px; height: 72px; }}
      .table-scroll {{ overflow: visible; }}
    }}
  </style>
</head>
<body>
  <div class="toolbar">
    <div><strong>Monthly Ledger Report</strong> · {month_label}</div>
    <div class="toolbar-actions">
      <button onclick="if (window.opener) window.close(); else history.back();">← Close</button>
      <button onclick="shareReport()">Share</button>
      <a href="/api/months/{m['id']}/export?society={quote(society_id)}">Download CSV</a>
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

    <div class="kpi-strip">
      <div class="kpi-tile primary"><div class="lbl">Closing Cash Balance</div><div class="val">{money(summary['closing_cash'])}</div></div>
      <div class="kpi-tile"><div class="lbl">Monthly Collection</div><div class="val">{money(summary['total_collected'])}</div></div>
      <div class="kpi-tile"><div class="lbl">Loans Disbursed</div><div class="val">{money(summary['loans_disbursed'])}</div></div>
      <div class="kpi-tile"><div class="lbl">Outstanding Loans</div><div class="val">{money(summary['total_outstanding_loans'])}</div></div>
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
          <td>{money(summary['total_due'])}</td>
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
        {actual_balance_line}
      </div>
      {loans_section}
    </div>

    {upi_report_box}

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


def build_member_statement_html(
    history: dict[str, Any],
    settings: dict[str, Any],
    period_label: str = "All available months",
    auto_print: bool = False,
) -> str:
    """Render a printable member statement with contribution and loan history."""
    member = history["member"]
    currency = settings.get("currency", "₹")
    society = settings.get("society_name", "Community Savings Society")

    def money(value: Any) -> str:
        return f"{currency}{int(value or 0):,}"

    rows = []
    for entry in history["entries"]:
        rows.append(
            "<tr>"
            f"<td>{MONTH_NAMES_EN[entry['month']]} {entry['year']}</td>"
            f"<td class='right'>{money(entry['share'])}</td>"
            f"<td class='right'>{money(entry['repaid_amount'])}</td>"
            f"<td class='right'>{money(entry['interest'])}</td>"
            f"<td class='right'>{money(entry['fine'])}</td>"
            f"<td class='right'>{money(entry['total_payable'])}</td>"
            f"<td class='right'>{money(entry['paid_amount'])}</td>"
            f"<td>{_html_escape(entry['paid_status'])}</td>"
            f"<td>{_html_escape(entry.get('receipt_no') or '—')}</td>"
            "</tr>"
        )
    loan_rows = "".join(
        "<tr>"
        f"<td>{MONTH_NAMES_EN[loan['month']]} {loan['year']}</td>"
        f"<td>{_html_escape(loan['purpose'] or '—')}</td>"
        f"<td class='right'>{money(loan['amount'])}</td>"
        f"<td>{_html_escape(loan['status'])}</td>"
        "</tr>"
        for loan in history["loans"]
    )
    entry_totals = {
        key: sum(int(entry.get(key) or 0) for entry in history["entries"])
        for key in ("share", "repaid_amount", "interest", "fine", "total_payable", "paid_amount")
    }
    ending_balance = int(history["entries"][0]["closing_loan_balance"]) if history["entries"] else 0
    print_script = "window.addEventListener('load', () => setTimeout(() => window.print(), 250));" if auto_print else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_html_escape(society)} — {_html_escape(member['name'])} statement</title>
<style>
  @page {{ size: A4 portrait; margin: 10mm; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Devanagari", Roboto, sans-serif; color: #0f172a; background: #f1f5f9; font-size: 13px; line-height: 1.45; font-variant-numeric: tabular-nums; }}
  .toolbar {{ position: sticky; top: 0; z-index: 20; background: #0f766e; color: #fff; padding: 12px clamp(14px, 2.5vw, 32px); display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.12); }}
  .toolbar-actions {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .toolbar button {{ font-family: inherit; font-size: 13px; font-weight: 600; border-radius: 8px; padding: 8px 14px; border: 1px solid rgba(255,255,255,0.32); background: rgba(255,255,255,0.14); color: #fff; cursor: pointer; }}
  .toolbar button.primary {{ background: #fff; color: #0f766e; border-color: #fff; }}
  .page {{ width: calc(100% - clamp(20px, 4vw, 64px)); max-width: 1280px; margin: 20px auto; background: #fff; padding: clamp(16px, 2.5vw, 28px); border: 1px solid #e2e8f0; border-radius: 14px; box-shadow: 0 4px 20px rgba(15, 23, 42, 0.06); }}
  .report-header {{ display: flex; justify-content: space-between; align-items: flex-end; gap: 12px; border-bottom: 2px solid #0f766e; padding-bottom: 12px; margin-bottom: 16px; flex-wrap: wrap; }}
  .report-header h1 {{ margin: 0; font-size: clamp(18px, 2vw, 24px); color: #0f766e; }}
  .muted {{ color: #64748b; font-size: 12.5px; }}
  .kpi-strip {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }}
  .kpi-tile {{ border: 1px solid #e2e8f0; background: #f8fafc; border-radius: 10px; padding: 12px 14px; }}
  .kpi-tile.primary {{ background: #ecfdf5; border-color: #99f6e4; }}
  .kpi-tile .lbl {{ font-size: 11.5px; color: #64748b; font-weight: 600; }}
  .kpi-tile .val {{ font-size: clamp(16px, 1.8vw, 21px); font-weight: 700; margin-top: 2px; }}
  .kpi-tile.primary .val {{ color: #0f766e; }}
  h3 {{ margin: 18px 0 8px; font-size: 15px; color: #0f766e; }}
  .table-scroll {{ width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
  th, td {{ border: 1px solid #e2e8f0; padding: 8px 10px; text-align: left; white-space: nowrap; }}
  th {{ background: #f0fdfa; color: #115e59; font-weight: 700; border-bottom: 2px solid #99f6e4; }}
  .right {{ text-align: right; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  @media screen and (max-width: 780px) {{ .kpi-strip {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} .page {{ width: calc(100% - 16px); margin: 10px auto; padding: 14px; }} }}
  @media print {{ body {{ background: #fff; font-size: 10px; }} .toolbar {{ display: none !important; }} .page {{ width: 100%; max-width: none; margin: 0; padding: 0; border: none; box-shadow: none; }} .table-scroll {{ overflow: visible; }} th, td {{ padding: 4px 6px; font-size: 9.5px; }} }}
</style></head><body>
<div class="toolbar">
  <div><strong>Member Statement</strong> · {_html_escape(member['name'])}</div>
  <div class="toolbar-actions">
    <button onclick="if (window.opener) window.close(); else history.back();">Close</button>
    <button class="primary" onclick="window.print()">Print / Save PDF</button>
  </div>
</div>
<div class="page">
  <div class="report-header">
    <div>
      <h1>{_html_escape(society)}</h1>
      <div class="muted">Member Statement · {_html_escape(period_label)}</div>
    </div>
    <div style="text-align:right;">
      <strong>{int(member['sr_no'])}. {_html_escape(member['name'])}</strong><br />
      <span class="muted">Phone: {_html_escape(member.get('phone') or '—')}</span>
    </div>
  </div>
  <div class="kpi-strip">
    <div class="kpi-tile primary"><div class="lbl">Current Loan Balance</div><div class="val">{money(ending_balance)}</div></div>
    <div class="kpi-tile"><div class="lbl">Total Shares Paid</div><div class="val">{money(entry_totals['share'])}</div></div>
    <div class="kpi-tile"><div class="lbl">Interest + Fines</div><div class="val">{money(entry_totals['interest'] + entry_totals['fine'])}</div></div>
    <div class="kpi-tile"><div class="lbl">Total Received</div><div class="val">{money(entry_totals['paid_amount'])}</div></div>
  </div>
  <h3>Monthly contributions and repayments</h3>
  <div class="table-scroll">
    <table><thead><tr><th>Month</th><th class="right">Share</th><th class="right">Principal repaid</th><th class="right">Interest</th><th class="right">Fine</th><th class="right">Total payable</th><th class="right">Received</th><th>Status</th><th>Receipt</th></tr></thead>
    <tbody>{''.join(rows) or '<tr><td colspan="9">No ledger entries for this period.</td></tr>'}</tbody></table>
  </div>
  <h3>Loans</h3>
  <div class="table-scroll">
    <table><thead><tr><th>Month</th><th>Purpose</th><th class="right">Amount</th><th>Status</th></tr></thead>
    <tbody>{loan_rows or '<tr><td colspan="4">No loans recorded for this period.</td></tr>'}</tbody></table>
  </div>
</div>
<script>{print_script}</script></body></html>"""

def build_member_passbook_html(
    history: dict[str, Any],
    settings: dict[str, Any],
    society_id: str = "default",
    auto_print: bool = False,
) -> str:
    """Render a shareable, read-only single-member passbook card with lifetime stats."""
    member = history["member"]
    entries = history.get("entries", [])
    loans = history.get("loans", [])
    cur = settings.get("currency", "₹")
    society = settings.get("society_name", "Community Savings Society")
    society_local = settings.get("society_name_local", "").strip()
    display_society = f"{society} ({society_local})" if society_local else society

    def money(v: Any) -> str:
        return f"{cur}{int(v or 0):,}"

    latest = entries[0] if entries else None
    total_shares = int(latest["total_share"]) if latest else sum(int(e.get("share") or 0) for e in entries)
    current_loan = int(latest["closing_loan_balance"]) if latest else 0
    credit_bal = int(latest["closing_credit"]) if latest else 0
    due_bal = int(latest["closing_due"]) if latest else 0
    total_interest_paid = sum(int(e.get("interest") or 0) for e in entries if e.get("paid_status") == "PAID")
    total_fine_paid = sum(int(e.get("fine") or 0) for e in entries if e.get("paid_status") == "PAID")
    paid_months = sum(1 for e in entries if e.get("paid_status") == "PAID")
    loans_disbursed = [l for l in loans if l.get("status") in ("APPROVED", "DISBURSED")]
    total_borrowed = sum(int(l.get("amount") or 0) for l in loans_disbursed)

    entry_rows = "".join(
        f"<tr>"
        f"<td>{MONTH_NAMES_EN[e['month']]} {e['year']}</td>"
        f"<td class='r'>{money(e.get('share'))}</td>"
        f"<td class='r'>{money(e.get('repaid_amount'))}</td>"
        f"<td class='r'>{money(e.get('interest'))}</td>"
        f"<td class='r'>{money(e.get('fine'))}</td>"
        f"<td class='r'><strong>{money(e.get('closing_loan_balance'))}</strong></td>"
        f"<td class='c'><span class='badge {'paid' if e.get('paid_status') == 'PAID' else 'pending'}'>{_html_escape(e.get('paid_status'))}</span></td>"
        f"</tr>"
        for e in entries
    ) or "<tr><td colspan='7' class='c muted'>No monthly entries recorded yet.</td></tr>"

    loan_rows = "".join(
        f"<tr>"
        f"<td>{MONTH_NAMES_EN[l['month']]} {l['year']}</td>"
        f"<td>{_html_escape(l.get('purpose') or '—')}</td>"
        f"<td class='r'><strong>{money(l.get('amount'))}</strong></td>"
        f"<td class='c'><span class='badge {'paid' if l.get('status') in ('APPROVED','DISBURSED') else 'pending'}'>{_html_escape(l.get('status'))}</span></td>"
        f"</tr>"
        for l in loans
    ) or "<tr><td colspan='4' class='c muted'>No loans recorded yet.</td></tr>"

    auto_print_js = "window.addEventListener('load', () => setTimeout(() => window.print(), 250));" if auto_print else ""
    status_label = "Active Member" if member.get("active", 1) else "Exited / Settled"
    status_cls = "paid" if member.get("active", 1) else "pending"

    passbook_upi_card = ""
    if is_upi_configured(settings) and member.get("active", 1):
        pending_amt = 0
        note_str = f"M{int(member['sr_no'])}"
        ref_str = f"SOC-M{int(member['id'])}"
        if latest and latest.get("paid_status") != "PAID":
            pending_amt = max(0, int(latest.get("total_payable") or 0) - int(latest.get("paid_amount") or 0))
            note_str = f"{MONTH_NAMES_EN[latest['month']][:3]} {latest['year']} M{int(member['sr_no'])}"
            ref_str = f"SOC-{latest['year']}{latest['month']:02d}-M{int(member['id'])}"
        pb_uri = build_upi_uri(settings, amount=pending_amt if pending_amt > 0 else None, note=note_str, ref=ref_str)
        if pb_uri:
            pb_svg = render_qr_svg(pb_uri, size=116)
            pb_payee = _html_escape(settings.get("upi_payee_name") or society)
            pb_upi_id = _html_escape(settings.get("upi_id", ""))
            amt_line = f"<div style='font-size:13px;font-weight:700;color:#0f766e;margin-top:4px;'>Pending due: {money(pending_amt)}</div>" if pending_amt > 0 else ""
            passbook_upi_card = (
                f"<div class='upi-card'>"
                f"<div class='upi-qr'>{pb_svg}</div>"
                f"<div>"
                f"<div class='upi-kicker'>Scan &amp; Pay via UPI</div>"
                f"<div style='font-size:14px;font-weight:700;margin-top:2px;'>{pb_payee}</div>"
                f"<div class='upi-code'>{pb_upi_id}</div>"
                f"{amt_line}"
                f"<a class='upi-pay-btn' href='{_html_escape(pb_uri)}'>Open UPI App</a>"
                f"</div>"
                f"</div>"
            )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
  <title>{_html_escape(member['name'])} — Member Passbook</title>
  <style>
    @page {{ size: A4 portrait; margin: 10mm; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", "Noto Sans Devanagari", Roboto, sans-serif; background: #f1f5f9; color: #0f172a; font-size: 13px; line-height: 1.45; font-variant-numeric: tabular-nums; }}
    .toolbar {{ position: sticky; top: 0; z-index: 20; background: #0f766e; color: #fff; padding: 12px clamp(14px, 2.5vw, 28px); display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; box-shadow: 0 2px 10px rgba(15,23,42,0.12); }}
    .toolbar-actions {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .toolbar a, .toolbar button {{ font-family: inherit; font-size: 13px; font-weight: 600; border-radius: 8px; padding: 8px 14px; border: 1px solid rgba(255,255,255,0.32); background: rgba(255,255,255,0.14); color: #fff; text-decoration: none; cursor: pointer; white-space: nowrap; }}
    .toolbar button.primary {{ background: #fff; color: #0f766e; border-color: #fff; }}
    .wrap {{ width: calc(100% - clamp(20px, 4vw, 56px)); max-width: 1040px; margin: 20px auto 36px; }}
    .card {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 16px; overflow: hidden; box-shadow: 0 8px 28px rgba(15,23,42,0.07); }}
    .hero {{ background: linear-gradient(135deg, #0f766e 0%, #0d9488 100%); color: #fff; padding: clamp(18px, 3vw, 28px); display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }}
    .hero h1 {{ margin: 0; font-size: clamp(20px, 2.6vw, 26px); letter-spacing: -0.02em; }}
    .hero .sub {{ margin-top: 4px; font-size: 13px; opacity: 0.9; }}
    .hero-right {{ text-align: right; }}
    .pill {{ display: inline-block; padding: 4px 11px; border-radius: 999px; background: rgba(255,255,255,0.18); border: 1px solid rgba(255,255,255,0.5); font-size: 11.5px; font-weight: 700; letter-spacing: 0.04em; }}
    .body {{ padding: clamp(16px, 2.5vw, 24px); }}
    .kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 18px; }}
    .kpi {{ border: 1px solid #e2e8f0; border-radius: 12px; padding: 12px 14px; background: #f8fafc; }}
    .kpi.accent {{ background: #ecfdf5; border-color: #99f6e4; }}
    .kpi .lbl {{ font-size: 11.5px; color: #64748b; font-weight: 600; }}
    .kpi .val {{ font-size: clamp(17px, 2vw, 22px); font-weight: 800; color: #0f172a; margin-top: 3px; }}
    .kpi.accent .val {{ color: #0f766e; }}
    .kpi .hint {{ font-size: 11px; color: #64748b; margin-top: 2px; }}
    .extra-strip {{ display: flex; gap: 16px; flex-wrap: wrap; padding: 10px 14px; border-radius: 10px; background: #f8fafc; border: 1px solid #e2e8f0; margin-bottom: 18px; font-size: 12.5px; }}
    h2 {{ margin: 18px 0 8px; font-size: 15px; color: #0f766e; }}
    .table-scroll {{ width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
    th, td {{ border: 1px solid #e2e8f0; padding: 8px 10px; text-align: left; white-space: nowrap; }}
    th {{ background: #f0fdfa; color: #115e59; font-weight: 700; border-bottom: 2px solid #99f6e4; }}
    th.r, td.r {{ text-align: right; }}
    th.c, td.c {{ text-align: center; }}
    tr:nth-child(even) td {{ background: #f8fafc; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
    .badge.paid {{ background: #dcfce7; color: #15803d; }}
    .badge.pending {{ background: #fef3c7; color: #b45309; }}
    .muted {{ color: #64748b; }}
    .foot {{ margin-top: 18px; padding-top: 12px; border-top: 1px dashed #cbd5e1; font-size: 11.5px; color: #64748b; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }}
    .upi-card {{ margin-top: 18px; padding: 14px 16px; border: 1px solid #99f6e4; background: #f0fdfa; border-radius: 12px; display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }}
    .upi-qr svg {{ display: block; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; }}
    .upi-kicker {{ font-size: 11px; font-weight: 800; letter-spacing: 0.08em; text-transform: uppercase; color: #0f766e; }}
    .upi-code {{ font-size: 13px; color: #334155; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; margin-top: 2px; }}
    .upi-pay-btn {{ display: inline-block; margin-top: 8px; padding: 7px 14px; border-radius: 8px; background: #0f766e; color: #fff; text-decoration: none; font-size: 12.5px; font-weight: 600; }}
    @media screen and (max-width: 720px) {{
      .kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .hero-right {{ text-align: left; }}
      .wrap {{ width: calc(100% - 16px); margin: 10px auto 24px; }}
    }}
    @media print {{
      body {{ background: #fff; font-size: 10px; }}
      .toolbar {{ display: none !important; }}
      .wrap {{ width: 100%; max-width: none; margin: 0; }}
      .card {{ border: none; box-shadow: none; }}
      .upi-pay-btn {{ display: none !important; }}
      .table-scroll {{ overflow: visible; }}
      th, td {{ padding: 4px 6px; font-size: 9.5px; }}
    }}
  </style>
</head>
<body>
  <div class="toolbar">
    <div><strong>Read-Only Member Passbook</strong> · {_html_escape(member['name'])}</div>
    <div class="toolbar-actions">
      <button onclick="if (window.opener) window.close(); else history.back();">Close</button>
      <button id="sharePassbookBtn" onclick="sharePassbook()">Share / Copy Link</button>
      <a href="/report/member/{int(member['id'])}?society={quote(society_id)}">Full Statement</a>
      <button class="primary" onclick="window.print()">Print / Save PDF</button>
    </div>
  </div>
  <div class="wrap">
    <div class="card">
      <div class="hero">
        <div>
          <span class="pill">READ-ONLY PASSBOOK</span>
          <h1 style="margin-top:8px;">{int(member['sr_no'])}. {_html_escape(member['name'])}</h1>
          <div class="sub">{_html_escape(display_society)} · Phone: {_html_escape(member.get('phone') or '—')}</div>
        </div>
        <div class="hero-right">
          <span class="pill">{status_label}</span>
          <div class="sub" style="margin-top:8px;">Paid Months: <strong>{paid_months}/{len(entries)}</strong></div>
        </div>
      </div>
      <div class="body">
        <div class="kpis">
          <div class="kpi accent"><div class="lbl">Lifetime Total Shares</div><div class="val">{money(total_shares)}</div><div class="hint">{paid_months} paid month(s)</div></div>
          <div class="kpi"><div class="lbl">Current Loan Balance</div><div class="val">{money(current_loan)}</div><div class="hint">{len(loans_disbursed)} loan(s) · {money(total_borrowed)} borrowed</div></div>
          <div class="kpi"><div class="lbl">Total Interest Paid</div><div class="val">{money(total_interest_paid)}</div><div class="hint">Fines paid: {money(total_fine_paid)}</div></div>
          <div class="kpi"><div class="lbl">Net Share Position</div><div class="val">{money(total_shares + credit_bal - current_loan - due_bal)}</div><div class="hint">Share − loan &amp; dues</div></div>
        </div>
        <div class="extra-strip">
          <span><strong>Advance Credit:</strong> {money(credit_bal)}</span>
          <span><strong>Shortfall / Due:</strong> {money(due_bal)}</span>
          <span><strong>Loans Taken:</strong> {len(loans_disbursed)}</span>
          <span><strong>Status:</strong> <span class="badge {status_cls}">{status_label}</span></span>
        </div>
        <h2>Monthly Passbook Ledger</h2>
        <div class="table-scroll">
          <table>
            <thead><tr><th>Month</th><th class="r">Share</th><th class="r">Principal Repaid</th><th class="r">Interest</th><th class="r">Fine</th><th class="r">Loan Balance</th><th class="c">Status</th></tr></thead>
            <tbody>{entry_rows}</tbody>
          </table>
        </div>
        <h2>Loans History</h2>
        <div class="table-scroll">
          <table>
            <thead><tr><th>Month</th><th>Purpose</th><th class="r">Amount</th><th class="c">Status</th></tr></thead>
            <tbody>{loan_rows}</tbody>
          </table>
        </div>
        {passbook_upi_card}
        <div class="foot">
          <span>Read-only member copy generated by {_html_escape(society)}.</span>
          <span>Tip: Share this link or use Print / Save PDF for WhatsApp.</span>
        </div>
      </div>
    </div>
  </div>
  <script>
    async function sharePassbook() {{
      const url = window.location.href.split('&print=')[0].split('?print=')[0];
      if (navigator.share) {{
        try {{ await navigator.share({{ title: document.title, url }}); return; }} catch (e) {{}}
      }}
      if (navigator.clipboard) {{
        await navigator.clipboard.writeText(url);
        const btn = document.getElementById("sharePassbookBtn");
        if (btn) {{
          const orig = btn.textContent;
          btn.textContent = "Link Copied!";
          setTimeout(() => btn.textContent = orig, 1800);
        }}
      }}
    }}
    {auto_print_js}
  </script>
</body>
</html>"""


def build_all_reports_html(db: SocietyDB, auto_print: bool = False, society_id: str = "default") -> str:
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
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Devanagari", Roboto, sans-serif; color: #0f172a; background: #f1f5f9; font-size: 13px; line-height: 1.45; font-variant-numeric: tabular-nums; }}
    .toolbar {{ position: sticky; top: 0; z-index: 20; background: #0f766e; color: #fff; padding: 12px clamp(14px, 2.5vw, 32px); display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; box-shadow: 0 2px 10px rgba(15, 23, 42, 0.12); }}
    .toolbar a, .toolbar button {{ font-family: inherit; font-size: 13px; font-weight: 600; border-radius: 8px; padding: 8px 14px; border: 1px solid rgba(255,255,255,0.32); background: rgba(255,255,255,0.14); color: #fff; text-decoration: none; cursor: pointer; white-space: nowrap; }}
    .toolbar button.primary {{ background: #fff; color: #0f766e; border-color: #fff; }}
    .page {{ width: calc(100% - clamp(20px, 4vw, 64px)); max-width: 1520px; margin: 20px auto; background: #fff; padding: clamp(16px, 2.5vw, 28px); box-shadow: 0 4px 20px rgba(15, 23, 42, 0.06); border: 1px solid #e2e8f0; border-radius: 14px; }}
    .report-header {{ display: flex; justify-content: space-between; align-items: flex-end; gap: 12px; border-bottom: 2px solid #0f766e; padding-bottom: 12px; margin-bottom: 16px; }}
    .report-header h1 {{ margin: 0; font-size: clamp(18px, 2vw, 24px); color: #0f766e; }}
    .report-header .meta {{ font-size: 12.5px; color: #475569; text-align: right; }}
    .kpi-strip {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }}
    .kpi-tile {{ border: 1px solid #e2e8f0; background: #f8fafc; border-radius: 10px; padding: 12px 14px; }}
    .kpi-tile.primary {{ background: #ecfdf5; border-color: #99f6e4; }}
    .kpi-tile .lbl {{ font-size: 11.5px; color: #64748b; font-weight: 600; }}
    .kpi-tile .val {{ font-size: clamp(16px, 1.8vw, 22px); font-weight: 700; color: #0f172a; margin-top: 2px; }}
    .kpi-tile.primary .val {{ color: #0f766e; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
    th, td {{ border: 1px solid #e2e8f0; padding: 8px 10px; text-align: right; white-space: nowrap; }}
    th {{ background: #f0fdfa; color: #115e59; font-weight: 700; font-size: 11.5px; border-bottom: 2px solid #99f6e4; }}
    th.l, td.l {{ text-align: left; }}
    th.c, td.c {{ text-align: center; }}
    td.name {{ font-weight: 600; }}
    td.remark {{ max-width: 180px; overflow: hidden; text-overflow: ellipsis; color: #475569; }}
    .badge {{ display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
    .badge.paid {{ background: #dcfce7; color: #15803d; }}
    .badge.pending {{ background: #fef3c7; color: #b45309; }}
    tr:nth-child(even) td {{ background: #f8fafc; }}
    tr.totals td {{ background: #f0fdfa; font-weight: 800; border-top: 2px solid #0f766e; color: #115e59; }}
    .bottom-grid {{ display: grid; grid-template-columns: 1fr 1.35fr; gap: 16px; margin-top: 18px; }}
    .sub-box {{ border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 16px; }}
    .sub-box h3 {{ margin: 0 0 10px; font-size: 14px; color: #0f766e; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; }}
    .rrow {{ display: flex; justify-content: space-between; gap: 12px; padding: 6px 0; font-size: 13px; border-bottom: 1px dashed #e2e8f0; }}
    .rrow.final {{ border-bottom: none; border-top: 2px solid #0f766e; font-weight: 800; font-size: 15px; color: #0f766e; padding-top: 9px; margin-top: 4px; }}
    .foot {{ margin-top: 14px; padding-top: 10px; border-top: 1px solid #e2e8f0; font-size: 11.5px; color: #64748b; display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }}
    .upi-strip {{ margin-top: 14px; border: 1px solid #99f6e4; background: #f0fdfa; border-radius: 10px; padding: 10px 14px; display: inline-flex; align-items: center; gap: 14px; }}
    .upi-qr svg {{ display: block; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; }}
    .upi-title {{ font-size: 12px; font-weight: 700; color: #0f766e; text-transform: uppercase; letter-spacing: 0.05em; }}
    .upi-payee {{ font-size: 13px; font-weight: 700; color: #0f172a; margin-top: 2px; }}
    .upi-id {{ font-size: 12.5px; color: #334155; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; margin-top: 2px; }}
    .upi-btn {{ display: inline-block; margin-top: 6px; padding: 5px 10px; border-radius: 6px; background: #0f766e; color: #fff; text-decoration: none; font-size: 11.5px; font-weight: 600; }}
    .table-scroll {{ width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }}
    @media screen and (max-width: 900px) {{ .kpi-strip {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} .bottom-grid {{ grid-template-columns: 1fr; }} }}
    @media screen and (max-width: 680px) {{ .toolbar {{ padding: 10px 12px; }} .page {{ width: calc(100% - 16px); margin: 10px auto; padding: 14px; }} .report-header {{ flex-direction: column; align-items: flex-start; }} .report-header .meta {{ text-align: left; }} .foot {{ flex-direction: column; }} }}
    @media print {{ body {{ background: #fff; font-size: 10px; }} .toolbar {{ display: none !important; }} .page {{ width: 100%; max-width: none; margin: 0; padding: 0; box-shadow: none; border: none; border-radius: 0; }} .page-break {{ page-break-after: always; }} table {{ font-size: 8.5px; }} th, td {{ padding: 2.5px 4px; border-color: #cbd5e1; }} .kpi-tile {{ padding: 5px 8px; }} .kpi-tile .val {{ font-size: 12px; }} .upi-btn {{ display: none !important; }} .table-scroll {{ overflow: visible; }} }}
  </style>
</head>
<body>
  <div class="toolbar">
    <div><strong>Complete Archive Report</strong> · {len(sections)} month(s)</div>
    <div style="display:flex;gap:6px;">
      <button onclick="if (window.opener) window.close(); else history.back();">← Close</button>
      <a href="/api/export/all.csv?society={quote(society_id)}">Download All CSV</a>
      <button class="primary" onclick="window.print()">Save / Export All PDF</button>
    </div>
  </div>
  {''.join(sections) if sections else '<div class="page">No months available yet.</div>'}
  <script>{auto_print_js}</script>
</body>
</html>"""
