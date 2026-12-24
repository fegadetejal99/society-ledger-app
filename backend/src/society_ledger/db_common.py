"""Shared SQLite schema, defaults, and timestamp helper."""

from __future__ import annotations

from datetime import datetime, timezone

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sr_no INTEGER NOT NULL,
    name TEXT NOT NULL,
    phone TEXT DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS months (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    meeting_date TEXT DEFAULT '21',
    opening_cash INTEGER NOT NULL DEFAULT 0,
    extra_adjustment INTEGER NOT NULL DEFAULT 0,
    extra_note TEXT DEFAULT '',
    actual_closing_cash INTEGER,
    actual_closing_bank INTEGER,
    reconciliation_note TEXT DEFAULT '',
    reconciled_at TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'OPEN',
    rollover_source_month_id INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE(year, month)
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month_id INTEGER NOT NULL,
    member_id INTEGER NOT NULL,
    share INTEGER NOT NULL DEFAULT 0,
    original_loan_amount INTEGER NOT NULL DEFAULT 0,
    opening_loan_balance INTEGER NOT NULL DEFAULT 0,
    repaid_amount INTEGER NOT NULL DEFAULT 0,
    closing_loan_balance INTEGER NOT NULL DEFAULT 0,
    interest INTEGER NOT NULL DEFAULT 0,
    fine INTEGER NOT NULL DEFAULT 0,
    total_payable INTEGER NOT NULL DEFAULT 0,
    paid_amount INTEGER NOT NULL DEFAULT 0,
    total_share INTEGER NOT NULL DEFAULT 0,
    paid_status TEXT NOT NULL DEFAULT 'PENDING',
    payment_method TEXT DEFAULT '',
    payment_date TEXT DEFAULT '',
    opening_credit INTEGER NOT NULL DEFAULT 0,
    opening_due INTEGER NOT NULL DEFAULT 0,
    closing_credit INTEGER NOT NULL DEFAULT 0,
    closing_due INTEGER NOT NULL DEFAULT 0,
    receipt_no TEXT DEFAULT '',
    remark TEXT DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE(month_id, member_id),
    FOREIGN KEY(month_id) REFERENCES months(id) ON DELETE CASCADE,
    FOREIGN KEY(member_id) REFERENCES members(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month_id INTEGER NOT NULL,
    member_id INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    term_months INTEGER DEFAULT 0,
    purpose TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'APPROVED',
    approvals_count INTEGER NOT NULL DEFAULT 0,
    disbursed_at TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(month_id) REFERENCES months(id) ON DELETE CASCADE,
    FOREIGN KEY(member_id) REFERENCES members(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    entity_label TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    created_at TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "society_name": "Community Savings Society",
    "society_name_local": "",
    "currency": "₹",
    "locale": "en-IN",
    "monthly_share": "1000",
    "monthly_interest_rate_pct": "1.0",
    "interest_basis": "opening",
    "interest_rounding": "nearest",
    "fine_per_day": "10",
    "due_day": "20",
    "default_meeting_day": "21",
    "max_members": "30",
    "share_plan_months": "36",
    "auto_backup_frequency": "daily",
    "auto_backup_keep": "10",
    "whatsapp_country_code": "91",
    "custom_reminder_footer": "Please submit your payment before the due date and share confirmation.",
    "whatsapp_template_en": "",
    "whatsapp_template_mr": "",
    "reminder_days_before_due": "5",
    "upi_enabled": "1",
    "upi_id": "",
    "upi_payee_name": "",
    "upi_note_prefix": "",
    "upi_include_amount": "1",
}

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
