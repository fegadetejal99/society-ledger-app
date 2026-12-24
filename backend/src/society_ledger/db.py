"""SQLite repository composed from focused domain method mixins."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from pathlib import Path
from typing import Any, Optional

from society_ledger.db_backups import BackupMethods
from society_ledger.db_audit import AuditMethods
from society_ledger.db_entries import EntryMethods
from society_ledger.db_common import DEFAULT_SETTINGS, SCHEMA_SQL, utc_now
from society_ledger.db_loans import LoanMethods
from society_ledger.db_members import MemberMethods
from society_ledger.db_months import MonthMethods
from society_ledger.upi import validate_upi_id


class SocietyDB(MemberMethods, EntryMethods, MonthMethods, LoanMethods, BackupMethods, AuditMethods):
    """Thread-safe lightweight SQLite wrapper (opens fresh connection per call)."""


    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir = self.db_path.parent / "backups"
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            # Migrate existing DBs cleanly if new columns are missing
            existing_cols = {
                r["name"] for r in conn.execute("PRAGMA table_info(ledger_entries)").fetchall()
            }
            migrations = [
                ("payment_date", "TEXT DEFAULT ''"),
                ("opening_credit", "INTEGER NOT NULL DEFAULT 0"),
                ("opening_due", "INTEGER NOT NULL DEFAULT 0"),
                ("closing_credit", "INTEGER NOT NULL DEFAULT 0"),
                ("closing_due", "INTEGER NOT NULL DEFAULT 0"),
                ("receipt_no", "TEXT DEFAULT ''"),
            ]
            for col_name, col_def in migrations:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE ledger_entries ADD COLUMN {col_name} {col_def}")
            month_cols = {r["name"] for r in conn.execute("PRAGMA table_info(months)").fetchall()}
            for col_name, col_def in (
                ("actual_closing_cash", "INTEGER"),
                ("actual_closing_bank", "INTEGER"),
                ("reconciliation_note", "TEXT DEFAULT ''"),
                ("reconciled_at", "TEXT DEFAULT ''"),
                ("rollover_source_month_id", "INTEGER"),
            ):
                if col_name not in month_cols:
                    conn.execute(f"ALTER TABLE months ADD COLUMN {col_name} {col_def}")
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_months_rollover_source
                ON months(rollover_source_month_id)
                WHERE rollover_source_month_id IS NOT NULL
                """
            )
            conn.execute(
                """
                UPDATE ledger_entries
                SET receipt_no = (
                    SELECT 'RCT-' || m.year || printf('%02d', m.month) || '-' || printf('%06d', ledger_entries.id)
                    FROM months m WHERE m.id = ledger_entries.month_id
                )
                WHERE paid_status = 'PAID' AND COALESCE(receipt_no, '') = ''
                """
            )
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value)
                )

    def _hash_pin(self, pin: str, salt: Optional[str] = None) -> str:
        salt_hex = salt or secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), 100_000)
        return f"{salt_hex}${dk.hex()}"

    def has_pin(self) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'treasurer_pin_hash'").fetchone()
            return bool(row and row["value"])

    def verify_pin(self, pin: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'treasurer_pin_hash'").fetchone()
            if not row or not row["value"]:
                return True
            stored = row["value"]
            if "$" not in stored:
                return False
            salt_hex, _ = stored.split("$", 1)
            candidate = self._hash_pin(pin, salt=salt_hex)
            return hmac.compare_digest(stored, candidate)

    def set_pin(self, new_pin: str) -> None:
        with self._connect() as conn:
            if not new_pin:
                conn.execute("DELETE FROM settings WHERE key = 'treasurer_pin_hash'")
            else:
                hashed = self._hash_pin(new_pin)
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES ('treasurer_pin_hash', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (hashed,),
                )

    def get_settings(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT key, value FROM settings WHERE key != 'treasurer_pin_hash'"
            ).fetchall()
            return {r["key"]: r["value"] for r in rows}

    def update_settings(self, updates: dict[str, Any]) -> dict[str, str]:
        allowed = set(DEFAULT_SETTINGS.keys())
        if "reminder_days_before_due" in updates:
            try:
                reminder_days = int(updates["reminder_days_before_due"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Reminder window must be a whole number from 0 to 31.") from exc
            if not 0 <= reminder_days <= 31:
                raise ValueError("Reminder window must be a whole number from 0 to 31.")
        for key in ("whatsapp_template_en", "whatsapp_template_mr"):
            if key in updates and len(str(updates[key])) > 2000:
                raise ValueError("WhatsApp templates must be 2,000 characters or fewer.")
        normalized = dict(updates)
        if "upi_id" in normalized:
            normalized["upi_id"] = validate_upi_id(str(normalized["upi_id"]))
        for bool_key in ("upi_enabled", "upi_include_amount"):
            if bool_key in normalized:
                val = str(normalized[bool_key]).strip().lower()
                normalized[bool_key] = "0" if val in ("0", "false", "no", "off") else "1"
        if "upi_payee_name" in normalized:
            pn = str(normalized["upi_payee_name"]).strip()
            if len(pn) > 80:
                raise ValueError("UPI payee name must be 80 characters or fewer.")
            normalized["upi_payee_name"] = pn
        if "upi_note_prefix" in normalized:
            np = str(normalized["upi_note_prefix"]).strip()
            if len(np) > 40:
                raise ValueError("UPI note prefix must be 40 characters or fewer.")
            normalized["upi_note_prefix"] = np
        with self._connect() as conn:
            for key, value in normalized.items():
                if key in allowed:
                    conn.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (key, str(value)),
                    )
        return self.get_settings()

    def seed_sample_if_empty(self) -> bool:
        """Create a small generic sample dataset if the DB has no members yet."""
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) AS c FROM members").fetchone()["c"]
            if count > 0:
                return False

        m1 = self.add_member("Member A (Sample)", sr_no=1)
        m2 = self.add_member("Member B (Sample)", sr_no=2)
        m3 = self.add_member("Member C (Sample)", sr_no=3)
        month = self.create_month(2026, 1, opening_cash=150000, meeting_date="21")
        mid = month["id"]
        self.upsert_entry(
            mid,
            m1["id"],
            share=1000,
            original_loan_amount=50000,
            opening_loan_balance=46000,
            repaid_amount=1000,
            paid_amount=2460,
            total_share=36000,
            paid_status="PAID",
            payment_method="UPI",
        )
        self.upsert_entry(
            mid,
            m2["id"],
            share=1000,
            original_loan_amount=30000,
            opening_loan_balance=15000,
            repaid_amount=2000,
            fine=20,
            paid_amount=3170,
            total_share=36000,
            paid_status="PAID",
            payment_method="Cash",
        )
        self.upsert_entry(
            mid,
            m3["id"],
            share=1000,
            total_share=36000,
            paid_status="PENDING",
            remark="Reminder sent",
        )
        self.create_loan(mid, m3["id"], amount=10000, purpose="Emergency", status="APPROVED")
        return True
