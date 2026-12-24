"""Data-driven WhatsApp reminder message formatting and wa.me links."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from society_ledger.upi import build_upi_uri, is_upi_configured
from society_ledger.whatsapp_locales import (
    TranslationPackRegistry,
    default_whatsapp_locales,
)

MONTH_NAMES_EN = default_whatsapp_locales.get_pack("en")["months"]
MONTH_NAMES_MR = default_whatsapp_locales.get_pack("mr")["months"]
DEFAULT_FOOTER_EN = default_whatsapp_locales.get_pack("en")["default_footer"]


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
    if len(digits) == 10 and cc:
        return f"{cc}{digits}"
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


def _resolve_footer(settings: dict[str, Any], pack: dict[str, Any]) -> str:
    configured = settings.get("custom_reminder_footer")
    if configured is None or configured == DEFAULT_FOOTER_EN:
        return pack["default_footer"]
    return configured


def _resolve_society_name(settings: dict[str, Any], lang: str) -> str:
    name_en = settings.get("society_name", "Community Savings Society")
    if lang == "en":
        return name_en
    return settings.get("society_name_local", "").strip() or name_en


def _build_member_whatsapp_text(
    entry: dict[str, Any],
    month: dict[str, Any],
    settings: dict[str, Any],
    lang: str = "en",
    registry: TranslationPackRegistry = default_whatsapp_locales,
) -> str:
    pack = registry.get_pack(lang)
    cur = settings.get("currency", "₹")
    society_name = _resolve_society_name(settings, lang)
    due_day = settings.get("due_day", "20")
    footer = _resolve_footer(settings, pack)
    month_name = pack["months"][month["month"]]
    member_name = entry.get("name", "")
    is_paid = entry.get("paid_status") == "PAID"
    loan_balance = int(entry.get("closing_loan_balance") or 0)
    loan_repayment = int(entry.get("repaid_amount") or 0)
    paid_amount = int(entry.get("paid_amount") or 0)
    remaining_due = max(0, int(entry.get("total_payable") or 0) - paid_amount)
    upi_id = str(settings.get("upi_id") or "").strip() if is_upi_configured(settings) else ""
    upi_uri = (
        build_upi_uri(
            settings,
            amount=remaining_due if remaining_due > 0 else None,
            note=f"{MONTH_NAMES_EN[month['month']][:3]} {month['year']} M{entry.get('sr_no') or entry.get('member_id')}",
            ref=f"SOC-{month['year']}{month['month']:02d}-M{entry.get('member_id')}",
        )
        if (upi_id and not is_paid)
        else ""
    )

    detail_fields = (
        (pack["share"], entry.get("share")),
        (pack["repaid"], entry.get("repaid_amount")),
        (pack["interest"], entry.get("interest")),
        (pack["fine"], entry.get("fine")),
        (pack["prior_credit"], entry.get("opening_credit")),
        (pack["prior_due"], entry.get("opening_due")),
    )

    custom_template = str(settings.get(f"whatsapp_template_{lang}", "") or "").strip()
    if custom_template:
        payment_details = []
        if is_paid:
            payment_details.append(f"*{pack['paid_heading'].format(month=month_name, year=month['year'])}*")
            if paid_amount:
                payment_details.append(f"{pack['amount_received']}: *{cur}{paid_amount:,}*")
        else:
            payment_details.extend(
                f"- {label}: *{cur}{int(amount):,}*" for label, amount in detail_fields if amount
            )
        loan_prompt = pack["loan_prompt_now"] if (loan_balance and not loan_repayment) else ""
        values = {
            "society": society_name,
            "member": member_name,
            "month": month_name,
            "year": str(month["year"]),
            "payment_details": "\n".join(payment_details),
            "loan_balance": f"{cur}{loan_balance:,}" if loan_balance else "",
            "loan_prompt": loan_prompt,
            "due_date": f"{due_day} {month_name} {month['year']}",
            "footer": footer if not is_paid else "",
            "status": pack["status_paid"] if is_paid else pack["status_unpaid"],
            "upi_id": upi_id if not is_paid else "",
            "upi_link": upi_uri,
        }
        return re.sub(
            r"\{([a-z_]+)\}",
            lambda match: values.get(match.group(1), match.group(0)),
            custom_template,
        )

    lines = [
        f"*{society_name}*",
        "--------------",
        pack["greeting"].format(member=member_name),
    ]
    if is_paid:
        lines.extend(["", f"*{pack['paid_heading'].format(month=month_name, year=month['year'])}*"])
        if paid_amount:
            lines.append(f"{pack['amount_received']}: *{cur}{paid_amount:,}*")
        else:
            lines.append(pack["thanks"])
        if loan_balance:
            lines.append(f"- {pack['remaining_loan']}: *{cur}{loan_balance:,}*")
            if not loan_repayment:
                lines.append(pack["loan_prompt_next"])
    else:
        lines.extend(["", f"*{pack['summary_heading'].format(month=month_name, year=month['year'])}*"])
        for label, amount in detail_fields:
            if amount:
                lines.append(f"- {label}: *{cur}{int(amount):,}*")
        if loan_balance:
            lines.append(f"- {pack['remaining_loan']}: *{cur}{loan_balance:,}*")
        if loan_balance and not loan_repayment:
            lines.append(pack["loan_prompt_now"])
        lines.extend(["", f"*{pack['due_date'].format(day=due_day, month=month_name, year=month['year'])}*"])
        if upi_id:
            lines.extend(["", f"- {pack['upi_id_label']}: {upi_id}"])
            if upi_uri:
                lines.append(f"{pack['upi_pay_link_label']}: {upi_uri}")
        if footer:
            lines.extend(["", footer])
    return "\n".join(lines)


def _build_group_reminder(
    sheet: dict[str, Any],
    lang: str,
    registry: TranslationPackRegistry = default_whatsapp_locales,
) -> str:
    pack = registry.get_pack(lang)
    month = sheet["month"]
    settings = sheet["settings"]
    society_name = _resolve_society_name(settings, lang)
    month_name = pack["months"][month["month"]]
    due_day = settings.get("due_day", "20")
    footer = _resolve_footer(settings, pack)
    unpaid = [e for e in sheet["entries"] if e["paid_status"] != "PAID"]

    text = (
        f"*{society_name}*\n"
        f"*{pack['group_reminder_heading'].format(month=month_name, year=month['year'])}*\n"
        f"{pack['group_due_date'].format(day=due_day, month=month_name, year=month['year'])}\n\n"
    )
    if unpaid:
        lines = [f"{e['sr_no']}. {e['name']}" for e in unpaid]
        text += f"{pack['pending_members']}\n" + "\n".join(lines) + f"\n\n{footer}"
    else:
        text += pack["all_paid"]
    return text


def _build_group_summary(
    sheet: dict[str, Any],
    lang: str,
    registry: TranslationPackRegistry = default_whatsapp_locales,
) -> str:
    pack = registry.get_pack(lang)
    month = sheet["month"]
    settings = sheet["settings"]
    summary = sheet["summary"]
    cur = settings.get("currency", "₹")
    rate = settings.get("monthly_interest_rate_pct", "1.0")
    society_name = _resolve_society_name(settings, lang)
    month_name = pack["months"][month["month"]]

    lines = [
        f"*{society_name} — {pack['group_summary_heading'].format(month=month_name, year=month['year'])}*",
        f"- {pack['sum_shares']}: {cur}{summary['total_share_collected']:,}",
        f"- {pack['sum_repaid']}: {cur}{summary['total_repaid']:,}",
        f"- {pack['sum_interest'].format(rate=rate)}: {cur}{summary['total_interest']:,}",
        f"- {pack['sum_fines']}: {cur}{summary['total_fine']:,}",
        f"- {pack['sum_total_due']}: {cur}{summary['total_due']:,}",
        f"- {pack['sum_collected']}: {cur}{summary['total_collected']:,}",
    ]
    if summary["extra_adjustment"]:
        lines.append(f"- {pack['sum_extra']}: +{cur}{summary['extra_adjustment']:,}")
    lines.extend([
        f"- {pack['sum_opening']}: {cur}{summary['opening_cash']:,}",
        f"- {pack['sum_available']}: {cur}{summary['total_available']:,}",
        f"- {pack['sum_loans']}: -{cur}{summary['loans_disbursed']:,}",
        f"- *{pack['sum_closing']}: {cur}{summary['closing_cash']:,}*",
    ])
    return "\n".join(lines)


def build_whatsapp_messages(
    sheet: dict[str, Any],
    registry: TranslationPackRegistry = default_whatsapp_locales,
) -> dict[str, Any]:
    month = sheet["month"]
    settings = sheet["settings"]
    country_code = settings.get("whatsapp_country_code", "91")
    codes = registry.supported_codes()

    disbursed_loan_amounts: dict[int, int] = {}
    for loan in sheet["loans"]:
        if loan.get("status") in ("APPROVED", "DISBURSED"):
            member_id = int(loan["member_id"])
            disbursed_loan_amounts[member_id] = disbursed_loan_amounts.get(member_id, 0) + int(loan["amount"])

    upi_ready = is_upi_configured(settings)
    payload: dict[str, Any] = {
        "country_code": country_code,
        "languages": registry.list_languages(),
        "upi_enabled": upi_ready,
        "upi_id": str(settings.get("upi_id") or "").strip() if upi_ready else "",
    }
    for code in codes:
        rem = _build_group_reminder(sheet, code, registry=registry)
        summ = _build_group_summary(sheet, code, registry=registry)
        payload[f"reminder_{code}"] = rem
        payload[f"summary_{code}"] = summ
        payload[f"reminder_group_url_{code}"] = build_whatsapp_url(rem)
        payload[f"summary_group_url_{code}"] = build_whatsapp_url(summ)

    members_out = []
    for e in sheet["entries"]:
        phone = str(e.get("phone") or "").strip()
        norm_phone = normalize_whatsapp_phone(phone, country_code)
        message_entry = {
            **e,
            "closing_loan_balance": int(e.get("closing_loan_balance") or 0)
            + disbursed_loan_amounts.get(int(e["member_id"]), 0),
        }
        rem_due = max(0, int(e.get("total_payable") or 0) - int(e.get("paid_amount") or 0))
        member_upi_uri = (
            build_upi_uri(
                settings,
                amount=rem_due if rem_due > 0 else None,
                note=f"{MONTH_NAMES_EN[month['month']][:3]} {month['year']} M{e.get('sr_no') or e.get('member_id')}",
                ref=f"SOC-{month['year']}{month['month']:02d}-M{e.get('member_id')}",
            )
            if (upi_ready and e["paid_status"] != "PAID")
            else ""
        )
        member_payload: dict[str, Any] = {
            "member_id": e["member_id"],
            "sr_no": e["sr_no"],
            "name": e["name"],
            "phone": phone,
            "normalized_phone": norm_phone,
            "paid_status": e["paid_status"],
            "total_payable": e["total_payable"],
            "remaining_due": rem_due,
            "upi_uri": member_upi_uri,
        }
        for code in codes:
            msg = _build_member_whatsapp_text(message_entry, month, settings, lang=code, registry=registry)
            member_payload[f"message_{code}"] = msg
            member_payload[f"wa_url_{code}"] = build_whatsapp_url(msg, norm_phone, country_code) if norm_phone else ""
        members_out.append(member_payload)

    payload["members"] = members_out
    return payload
