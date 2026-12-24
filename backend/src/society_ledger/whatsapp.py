"""WhatsApp reminder message formatting and wa.me links."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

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
    default_footer_en = "Please submit your payment before the due date and share confirmation."
    configured_footer = settings.get("custom_reminder_footer")
    if configured_footer is None or configured_footer == default_footer_en:
        footer = (
            "कृपया देय तारखेपूर्वी हप्ता जमा करून पावती पाठवा."
            if lang == "mr"
            else default_footer_en
        )
    else:
        footer = configured_footer
    m_mr = MONTH_NAMES_MR[month["month"]]
    m_en = MONTH_NAMES_EN[month["month"]]
    member_name = entry.get("name", "")
    is_paid = entry.get("paid_status") == "PAID"
    loan_balance = int(entry.get("closing_loan_balance") or 0)
    loan_repayment = int(entry.get("repaid_amount") or 0)

    custom_template = str(settings.get(f"whatsapp_template_{lang}", "") or "").strip()
    if custom_template:
        month_name = m_mr if lang == "mr" else m_en
        payment_details = []
        if is_paid:
            payment_details.append(
                f"✅ *{month_name} {month['year']} चा हप्ता जमा झाला*"
                if lang == "mr"
                else f"✅ *{month_name} {month['year']} payment received*"
            )
            paid_amount = int(entry.get("paid_amount") or 0)
            if paid_amount:
                payment_details.append(
                    f"जमा रक्कम: *{cur}{paid_amount:,}*"
                    if lang == "mr"
                    else f"Amount received: *{cur}{paid_amount:,}*"
                )
        else:
            fields = (
                (
                    ("💰 मासिक हप्ता", entry.get("share")),
                    ("📉 कर्ज मुद्दल परतफेड", entry.get("repaid_amount")),
                    ("📈 व्याज", entry.get("interest")),
                    ("⚠️ दंड", entry.get("fine")),
                    ("➖ मागील जमा", entry.get("opening_credit")),
                    ("➕ मागील बाकी", entry.get("opening_due")),
                )
                if lang == "mr"
                else (
                    ("💰 Monthly share", entry.get("share")),
                    ("📉 Principal repaid", entry.get("repaid_amount")),
                    ("📈 Interest", entry.get("interest")),
                    ("⚠️ Late fine", entry.get("fine")),
                    ("➖ Prior credit", entry.get("opening_credit")),
                    ("➕ Prior due", entry.get("opening_due")),
                )
            )
            payment_details.extend(
                f"{label}: *{cur}{int(amount):,}*" for label, amount in fields if amount
            )
        loan_prompt = ""
        if loan_balance and not loan_repayment:
            loan_prompt = (
                "कृपया या महिन्याच्या हप्त्यासोबत ठरलेली कर्ज परतफेड देखील जमा करा."
                if lang == "mr"
                else "Please include your agreed loan repayment with this month's payment."
            )
        footer_text = footer if not is_paid else ""
        values = {
            "society": name_local if lang == "mr" else name_en,
            "member": member_name,
            "month": month_name,
            "year": str(month["year"]),
            "payment_details": "\n".join(payment_details),
            "loan_balance": f"{cur}{loan_balance:,}" if loan_balance else "",
            "loan_prompt": loan_prompt,
            "due_date": f"{due_day} {month_name} {month['year']}",
            "footer": footer_text,
            "status": (
                "हप्ता जमा झाला" if is_paid else "हप्ता तपशील"
            ) if lang == "mr" else ("Payment received" if is_paid else "Payment summary"),
        }
        return re.sub(
            r"\{([a-z_]+)\}",
            lambda match: values.get(match.group(1), match.group(0)),
            custom_template,
        )

    if lang == "mr":
        lines = [f"*{name_local}*", "━━━━━━━━━━━━━━", f"नमस्कार {member_name} 🙏"]
        if is_paid:
            paid_amount = int(entry.get("paid_amount") or 0)
            lines.extend(["", f"✅ *{m_mr} {month['year']} चा हप्ता जमा झाला*"])
            if paid_amount:
                lines.append(f"जमा रक्कम: *{cur}{paid_amount:,}*")
            else:
                lines.append("धन्यवाद!")
            if loan_balance:
                lines.append(f"🏦 उर्वरित कर्ज: *{cur}{loan_balance:,}*")
                if not loan_repayment:
                    lines.append("कृपया पुढील हप्त्यासोबत ठरलेली कर्ज परतफेड देखील जमा करा.")
        else:
            lines.extend(["", f"*{m_mr} {month['year']} चा हप्ता तपशील*"])
            if entry.get("share"):
                lines.append(f"💰 मासिक हप्ता: *{cur}{entry['share']:,}*")
            if entry.get("repaid_amount"):
                lines.append(f"📉 कर्ज मुद्दल परतफेड: *{cur}{entry['repaid_amount']:,}*")
            if entry.get("interest"):
                lines.append(f"📈 व्याज: *{cur}{entry['interest']:,}*")
            if entry.get("fine"):
                lines.append(f"⚠️ दंड: *{cur}{entry['fine']:,}*")
            if entry.get("opening_credit"):
                lines.append(f"➖ मागील जमा: *{cur}{entry['opening_credit']:,}*")
            if entry.get("opening_due"):
                lines.append(f"➕ मागील बाकी: *{cur}{entry['opening_due']:,}*")
            if loan_balance:
                lines.append(f"🏦 उर्वरित कर्ज: *{cur}{loan_balance:,}*")
            if loan_balance and not loan_repayment:
                lines.append("कृपया या महिन्याच्या हप्त्यासोबत ठरलेली कर्ज परतफेड देखील जमा करा.")
            lines.extend(["", f"📅 *देय तारीख: {due_day} {m_mr}*"])
            if footer:
                lines.extend(["", footer])
        return "\n".join(lines)

    lines = [f"*{name_en}*", "━━━━━━━━━━━━━━", f"Hello {member_name} 👋"]
    if is_paid:
        paid_amount = int(entry.get("paid_amount") or 0)
        lines.extend(["", f"✅ *{m_en} {month['year']} payment received*"])
        if paid_amount:
            lines.append(f"Amount received: *{cur}{paid_amount:,}*")
        else:
            lines.append("Thank you for your payment!")
        if loan_balance:
            lines.append(f"🏦 Remaining loan: *{cur}{loan_balance:,}*")
            if not loan_repayment:
                lines.append("Please include your agreed loan repayment with your next payment.")
    else:
        lines.extend(["", f"*{m_en} {month['year']} Payment Summary*"])
        if entry.get("share"):
            lines.append(f"💰 Monthly share: *{cur}{entry['share']:,}*")
        if entry.get("repaid_amount"):
            lines.append(f"📉 Principal repaid: *{cur}{entry['repaid_amount']:,}*")
        if entry.get("interest"):
            lines.append(f"📈 Interest: *{cur}{entry['interest']:,}*")
        if entry.get("fine"):
            lines.append(f"⚠️ Late fine: *{cur}{entry['fine']:,}*")
        if entry.get("opening_credit"):
            lines.append(f"➖ Prior credit: *{cur}{entry['opening_credit']:,}*")
        if entry.get("opening_due"):
            lines.append(f"➕ Prior due: *{cur}{entry['opening_due']:,}*")
        if loan_balance:
            lines.append(f"🏦 Remaining loan: *{cur}{loan_balance:,}*")
        if loan_balance and not loan_repayment:
            lines.append("Please include your agreed loan repayment with this month's payment.")
        lines.extend(["", f"📅 *Due date: {due_day} {m_en} {month['year']}*"])
        if footer:
            lines.extend(["", footer])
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
        f"• Shares due: {cur}{summary['total_share_collected']:,}\n"
        f"• Loan Repaid: {cur}{summary['total_repaid']:,}\n"
        f"• Interest ({rate}%): {cur}{summary['total_interest']:,}\n"
        f"• Fines: {cur}{summary['total_fine']:,}\n"
        f"• Total due: {cur}{summary['total_due']:,}\n"
        f"• Collected: {cur}{summary['total_collected']:,}\n"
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
        f"• देय हप्ते: {cur}{summary['total_share_collected']:,}\n"
        f"• कर्ज परतफेड: {cur}{summary['total_repaid']:,}\n"
        f"• व्याज ({rate}%): {cur}{summary['total_interest']:,}\n"
        f"• दंड: {cur}{summary['total_fine']:,}\n"
        f"• एकूण देय: {cur}{summary['total_due']:,}\n"
        f"• प्रत्यक्ष जमा: {cur}{summary['total_collected']:,}\n"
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
