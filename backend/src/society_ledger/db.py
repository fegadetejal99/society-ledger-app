"""SQLite repository and schema for the society ledger application."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from society_ledger.calculator import (
    calculate_carry_forward,
    calculate_closing_balance,
    calculate_days_late,
    calculate_late_fine,
    calculate_month_summary,
    calculate_monthly_interest,
    calculate_next_opening_balance,
    calculate_row_total,
)
from society_ledger.loan_history import build_loan_history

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
    status TEXT NOT NULL DEFAULT 'OPEN',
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
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SocietyDB:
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
            ]
            for col_name, col_def in migrations:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE ledger_entries ADD COLUMN {col_name} {col_def}")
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
        with self._connect() as conn:
            for key, value in updates.items():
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

    def list_members(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            members = [
                dict(r) for r in conn.execute("SELECT * FROM members ORDER BY sr_no, id").fetchall()
            ]
            # Enrich each member with latest share/loan balances and lifetime totals
            for mb in members:
                mid = mb["id"]
                latest = conn.execute(
                    """
                    SELECT e.total_share, e.original_loan_amount, e.closing_loan_balance,
                           e.closing_credit, e.closing_due, e.paid_status,
                           m.year AS latest_year, m.month AS latest_month
                    FROM ledger_entries e
                    JOIN months m ON m.id = e.month_id
                    WHERE e.member_id = ?
                    ORDER BY m.year DESC, m.month DESC
                    LIMIT 1
                    """,
                    (mid,),
                ).fetchone()
                agg = conn.execute(
                    """
                    SELECT
                        COALESCE(SUM(CASE WHEN paid_status = 'PAID' THEN interest ELSE 0 END), 0) AS total_interest_paid,
                        COALESCE(SUM(CASE WHEN paid_status = 'PAID' THEN fine ELSE 0 END), 0) AS total_fine_paid,
                        COALESCE(SUM(CASE WHEN paid_status = 'PAID' THEN 1 ELSE 0 END), 0) AS months_paid,
                        COUNT(*) AS months_recorded
                    FROM ledger_entries
                    WHERE member_id = ?
                    """,
                    (mid,),
                ).fetchone()
                loan_count = conn.execute(
                    "SELECT COUNT(*) AS c FROM loans WHERE member_id = ? AND status IN ('APPROVED','DISBURSED')",
                    (mid,),
                ).fetchone()["c"]

                mb["total_share"] = int(latest["total_share"]) if latest else 0
                mb["original_loan_amount"] = int(latest["original_loan_amount"]) if latest else 0
                mb["current_loan_balance"] = int(latest["closing_loan_balance"]) if latest else 0
                mb["closing_credit"] = int(latest["closing_credit"]) if latest else 0
                mb["closing_due"] = int(latest["closing_due"]) if latest else 0
                mb["latest_status"] = latest["paid_status"] if latest else "NEW"
                mb["total_interest_paid"] = int(agg["total_interest_paid"]) if agg else 0
                mb["total_fine_paid"] = int(agg["total_fine_paid"]) if agg else 0
                mb["months_paid"] = int(agg["months_paid"]) if agg else 0
                mb["months_recorded"] = int(agg["months_recorded"]) if agg else 0
                mb["loans_taken"] = int(loan_count)
            return members

    def add_member(
        self, name: str, phone: str = "", sr_no: Optional[int] = None, notes: str = ""
    ) -> dict[str, Any]:
        settings = self.get_settings()
        max_members = int(settings.get("max_members", "0") or 0)
        with self._connect() as conn:
            if max_members > 0:
                active_count = conn.execute(
                    "SELECT COUNT(*) AS c FROM members WHERE active = 1"
                ).fetchone()["c"]
                if int(active_count) >= max_members:
                    raise ValueError(
                        f"Member limit reached ({active_count}/{max_members}). Increase Max Members in Settings to add more."
                    )
            if sr_no is None:
                max_sr = conn.execute("SELECT COALESCE(MAX(sr_no), 0) AS m FROM members").fetchone()["m"]
                sr_no = int(max_sr) + 1
            cur = conn.execute(
                "INSERT INTO members (sr_no, name, phone, notes, created_at) VALUES (?, ?, ?, ?, ?)",
                (sr_no, name.strip(), phone.strip(), notes.strip(), utc_now()),
            )
            member_id = cur.lastrowid
            row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
            return dict(row)

    def update_member(self, member_id: int, updates: dict[str, Any]) -> Optional[dict[str, Any]]:
        fields = []
        params = []
        for col in ("sr_no", "name", "phone", "active", "notes"):
            if col in updates:
                fields.append(f"{col} = ?")
                params.append(updates[col])
        if not fields:
            return self.get_member(member_id)
        params.append(member_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE members SET {', '.join(fields)} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
            return dict(row) if row else None

    def get_member(self, member_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
            return dict(row) if row else None

    def get_member_history(self, member_id: int) -> dict[str, Any]:
        member = self.get_member(member_id)
        if not member:
            return {}
        with self._connect() as conn:
            entries = conn.execute(
                """
                SELECT e.*, m.year, m.month, m.meeting_date
                FROM ledger_entries e
                JOIN months m ON m.id = e.month_id
                WHERE e.member_id = ?
                ORDER BY m.year DESC, m.month DESC
                """,
                (member_id,),
            ).fetchall()
            loans = conn.execute(
                """
                SELECT l.*, m.year, m.month
                FROM loans l
                JOIN months m ON m.id = l.month_id
                WHERE l.member_id = ?
                ORDER BY l.id DESC
                """,
                (member_id,),
            ).fetchall()
            return {
                "member": member,
                "entries": [dict(r) for r in entries],
                "loans": [dict(r) for r in loans],
            }

    def get_loan_history(self) -> dict[str, Any]:
        with self._connect() as conn:
            members = [
                dict(row) for row in conn.execute(
                    "SELECT id, sr_no, name FROM members ORDER BY sr_no, id"
                ).fetchall()
            ]
            loan_rows = [
                dict(row) for row in conn.execute(
                    """
                    SELECT l.*, mb.sr_no, mb.name, m.year, m.month
                    FROM loans l
                    JOIN members mb ON mb.id = l.member_id
                    JOIN months m ON m.id = l.month_id
                    ORDER BY m.year DESC, m.month DESC, l.id DESC
                    """
                ).fetchall()
            ]
            ledger_rows = [
                dict(row) for row in conn.execute(
                    """
                    SELECT e.member_id, e.original_loan_amount, e.opening_loan_balance,
                           e.closing_loan_balance, m.year, m.month
                    FROM ledger_entries e
                    JOIN months m ON m.id = e.month_id
                    ORDER BY m.year, m.month
                    """
                ).fetchall()
            ]
            latest_month = conn.execute(
                "SELECT id FROM months ORDER BY year DESC, month DESC LIMIT 1"
            ).fetchone()
            current_disbursements = {}
            if latest_month:
                current_disbursements = {
                    int(row["member_id"]): int(row["amount"])
                    for row in conn.execute(
                        """
                        SELECT member_id, SUM(amount) AS amount
                        FROM loans
                        WHERE month_id = ? AND status IN ('APPROVED', 'DISBURSED')
                        GROUP BY member_id
                        """,
                        (latest_month["id"],),
                    ).fetchall()
                }

        return build_loan_history(members, loan_rows, ledger_rows, current_disbursements)

    def list_months(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM months ORDER BY year DESC, month DESC").fetchall()
            return [dict(r) for r in rows]

    def get_previous_closing_cash(self, year: int, month: int) -> tuple[int, Optional[dict[str, Any]]]:
        """Return (closing_cash, previous_month_dict) for the most recent month before (year, month)."""
        with self._connect() as conn:
            prev = conn.execute(
                """
                SELECT * FROM months
                WHERE (year < ?) OR (year = ? AND month < ?)
                ORDER BY year DESC, month DESC
                LIMIT 1
                """,
                (year, year, month),
            ).fetchone()
        if not prev:
            return 0, None
        sheet = self.get_month_sheet(prev["id"])
        if not sheet:
            return 0, dict(prev)
        return int(sheet["summary"]["closing_cash"]), dict(prev)

    def create_month(
        self,
        year: int,
        month: int,
        opening_cash: Optional[int] = None,
        meeting_date: str = "21",
        extra_adjustment: int = 0,
        extra_note: str = "",
    ) -> dict[str, Any]:
        if opening_cash is None:
            opening_cash, _ = self.get_previous_closing_cash(year, month)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO months (year, month, meeting_date, opening_cash, extra_adjustment, extra_note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (year, month, str(meeting_date), int(opening_cash), int(extra_adjustment), extra_note, utc_now()),
            )
            month_id = cur.lastrowid
            row = conn.execute("SELECT * FROM months WHERE id = ?", (month_id,)).fetchone()
            return dict(row)

    def update_month(self, month_id: int, updates: dict[str, Any]) -> Optional[dict[str, Any]]:
        fields = []
        params = []
        for col in ("meeting_date", "opening_cash", "extra_adjustment", "extra_note", "status"):
            if col in updates:
                fields.append(f"{col} = ?")
                params.append(updates[col])
        if fields:
            params.append(month_id)
            with self._connect() as conn:
                conn.execute(f"UPDATE months SET {', '.join(fields)} WHERE id = ?", params)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM months WHERE id = ?", (month_id,)).fetchone()
            return dict(row) if row else None

    def upsert_entry(
        self,
        month_id: int,
        member_id: int,
        share: Optional[int] = None,
        original_loan_amount: Optional[int] = None,
        opening_loan_balance: Optional[int] = None,
        repaid_amount: Optional[int] = None,
        interest: Optional[int] = None,
        fine: Optional[int] = None,
        paid_amount: Optional[int] = None,
        total_share: Optional[int] = None,
        paid_status: Optional[str] = None,
        payment_method: Optional[str] = None,
        payment_date: Optional[str] = None,
        opening_credit: Optional[int] = None,
        opening_due: Optional[int] = None,
        closing_credit: Optional[int] = None,
        closing_due: Optional[int] = None,
        remark: Optional[str] = None,
        auto_calc: bool = True,
    ) -> dict[str, Any]:
        settings = self.get_settings()
        rate_pct = float(settings.get("monthly_interest_rate_pct", "1.0"))
        interest_basis = settings.get("interest_basis", "opening")
        interest_rounding = settings.get("interest_rounding", "nearest")
        fine_per_day = float(settings.get("fine_per_day", "10"))
        due_day = int(settings.get("due_day", "20"))
        default_share = int(settings.get("monthly_share", "1000"))

        with self._connect() as conn:
            month_row = conn.execute("SELECT year, month FROM months WHERE id = ?", (month_id,)).fetchone()
            existing = conn.execute(
                "SELECT * FROM ledger_entries WHERE month_id = ? AND member_id = ?",
                (month_id, member_id),
            ).fetchone()
            base = dict(existing) if existing else {
                "share": default_share,
                "original_loan_amount": 0,
                "opening_loan_balance": 0,
                "repaid_amount": 0,
                "interest": 0,
                "fine": 0,
                "paid_amount": 0,
                "total_share": default_share,
                "paid_status": "PENDING",
                "payment_method": "",
                "payment_date": "",
                "opening_credit": 0,
                "opening_due": 0,
                "closing_credit": 0,
                "closing_due": 0,
                "remark": "",
            }

            new_share = int(share) if share is not None else int(base["share"])
            new_orig = (
                int(original_loan_amount)
                if original_loan_amount is not None
                else int(base["original_loan_amount"])
            )
            new_open = (
                int(opening_loan_balance)
                if opening_loan_balance is not None
                else int(base["opening_loan_balance"])
            )
            new_repaid = int(repaid_amount) if repaid_amount is not None else int(base["repaid_amount"])
            new_total_share = int(total_share) if total_share is not None else int(base["total_share"])
            new_status = paid_status if paid_status is not None else str(base["paid_status"])
            new_method = payment_method if payment_method is not None else str(base["payment_method"])
            new_pay_date = payment_date if payment_date is not None else str(base.get("payment_date") or "")
            new_open_credit = int(opening_credit) if opening_credit is not None else int(base.get("opening_credit") or 0)
            new_open_due = int(opening_due) if opening_due is not None else int(base.get("opening_due") or 0)
            new_remark = remark if remark is not None else str(base["remark"])

            if fine is not None:
                new_fine = int(fine)
            elif auto_calc and payment_date is not None and month_row:
                days_late = calculate_days_late(new_pay_date, month_row["year"], month_row["month"], due_day)
                new_fine = calculate_late_fine(days_late, fine_per_day)
            else:
                new_fine = int(base["fine"])

            if interest is not None:
                new_interest = int(interest)
            elif auto_calc:
                new_interest = calculate_monthly_interest(
                    new_open,
                    rate_pct,
                    repaid_amount=new_repaid,
                    interest_basis=interest_basis,
                    rounding=interest_rounding,
                )
            else:
                new_interest = int(base["interest"])

            new_closing = calculate_closing_balance(new_open, new_repaid)
            new_total = calculate_row_total(
                new_share, new_repaid, new_interest, new_fine,
                opening_due=new_open_due, opening_credit=new_open_credit,
            )

            if paid_amount is not None:
                new_paid = int(paid_amount)
            elif new_status == "PAID":
                new_paid = new_total
            else:
                new_paid = int(base["paid_amount"]) if new_status != "PENDING" else 0

            # Compute carry-forward credit/due if explicitly passed OR paid_amount differs from total
            if closing_credit is not None or closing_due is not None:
                new_close_credit = int(closing_credit) if closing_credit is not None else int(base.get("closing_credit") or 0)
                new_close_due = int(closing_due) if closing_due is not None else int(base.get("closing_due") or 0)
            elif paid_amount is not None and new_paid > 0:
                new_close_credit, new_close_due = calculate_carry_forward(new_total, new_paid)
            else:
                new_close_credit = int(base.get("closing_credit") or 0)
                new_close_due = int(base.get("closing_due") or 0)

            conn.execute(
                """
                INSERT INTO ledger_entries (
                    month_id, member_id, share, original_loan_amount, opening_loan_balance,
                    repaid_amount, closing_loan_balance, interest, fine, total_payable,
                    paid_amount, total_share, paid_status, payment_method, payment_date,
                    opening_credit, opening_due, closing_credit, closing_due, remark, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(month_id, member_id) DO UPDATE SET
                    share = excluded.share,
                    original_loan_amount = excluded.original_loan_amount,
                    opening_loan_balance = excluded.opening_loan_balance,
                    repaid_amount = excluded.repaid_amount,
                    closing_loan_balance = excluded.closing_loan_balance,
                    interest = excluded.interest,
                    fine = excluded.fine,
                    total_payable = excluded.total_payable,
                    paid_amount = excluded.paid_amount,
                    total_share = excluded.total_share,
                    paid_status = excluded.paid_status,
                    payment_method = excluded.payment_method,
                    payment_date = excluded.payment_date,
                    opening_credit = excluded.opening_credit,
                    opening_due = excluded.opening_due,
                    closing_credit = excluded.closing_credit,
                    closing_due = excluded.closing_due,
                    remark = excluded.remark,
                    updated_at = excluded.updated_at
                """,
                (
                    month_id,
                    member_id,
                    new_share,
                    new_orig,
                    new_open,
                    new_repaid,
                    new_closing,
                    new_interest,
                    new_fine,
                    new_total,
                    new_paid,
                    new_total_share,
                    new_status,
                    new_method,
                    new_pay_date,
                    new_open_credit,
                    new_open_due,
                    new_close_credit,
                    new_close_due,
                    new_remark,
                    utc_now(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM ledger_entries WHERE month_id = ? AND member_id = ?",
                (month_id, member_id),
            ).fetchone()
            return dict(row)

    def create_loan(
        self,
        month_id: int,
        member_id: int,
        amount: int,
        term_months: int = 0,
        purpose: str = "",
        status: str = "REQUESTED",
        approvals_count: int = 0,
    ) -> dict[str, Any]:
        disbursed_at = utc_now() if status in ("APPROVED", "DISBURSED") else ""
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO loans (month_id, member_id, amount, term_months, purpose, status, approvals_count, disbursed_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (month_id, member_id, int(amount), int(term_months), purpose.strip(), status, int(approvals_count), disbursed_at, utc_now()),
            )
            row = conn.execute(
                """
                SELECT l.*, mb.name AS member_name, mb.sr_no AS sr_no
                FROM loans l
                JOIN members mb ON mb.id = l.member_id
                WHERE l.id = ?
                """,
                (cur.lastrowid,),
            ).fetchone()
            return dict(row)

    def update_loan(self, loan_id: int, updates: dict[str, Any]) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
            if not existing:
                return None
            new_status = updates.get("status", existing["status"])
            new_votes = updates.get("approvals_count", existing["approvals_count"])
            disbursed_at = existing["disbursed_at"]
            if new_status in ("APPROVED", "DISBURSED") and not disbursed_at:
                disbursed_at = utc_now()
            conn.execute(
                "UPDATE loans SET status = ?, approvals_count = ?, disbursed_at = ? WHERE id = ?",
                (new_status, int(new_votes), disbursed_at, loan_id),
            )
            row = conn.execute(
                """
                SELECT l.*, mb.name AS member_name, mb.sr_no AS sr_no
                FROM loans l
                JOIN members mb ON mb.id = l.member_id
                WHERE l.id = ?
                """,
                (loan_id,),
            ).fetchone()
            return dict(row)

    def delete_loan(self, loan_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM loans WHERE id = ?", (loan_id,))
            return cur.rowcount > 0

    def get_month_sheet(self, month_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            month_row = conn.execute("SELECT * FROM months WHERE id = ?", (month_id,)).fetchone()
            if not month_row:
                return None
            month = dict(month_row)
            rows = conn.execute(
                """
                SELECT
                    mb.id AS member_id,
                    mb.sr_no,
                    mb.name,
                    mb.phone,
                    mb.active,
                    e.id AS entry_id,
                    COALESCE(e.share, 0) AS share,
                    COALESCE(e.original_loan_amount, 0) AS original_loan_amount,
                    COALESCE(e.opening_loan_balance, 0) AS opening_loan_balance,
                    COALESCE(e.repaid_amount, 0) AS repaid_amount,
                    COALESCE(e.closing_loan_balance, 0) AS closing_loan_balance,
                    COALESCE(e.interest, 0) AS interest,
                    COALESCE(e.fine, 0) AS fine,
                    COALESCE(e.total_payable, 0) AS total_payable,
                    COALESCE(e.paid_amount, 0) AS paid_amount,
                    COALESCE(e.total_share, 0) AS total_share,
                    COALESCE(e.paid_status, 'PENDING') AS paid_status,
                    COALESCE(e.payment_method, '') AS payment_method,
                    COALESCE(e.payment_date, '') AS payment_date,
                    COALESCE(e.opening_credit, 0) AS opening_credit,
                    COALESCE(e.opening_due, 0) AS opening_due,
                    COALESCE(e.closing_credit, 0) AS closing_credit,
                    COALESCE(e.closing_due, 0) AS closing_due,
                    COALESCE(e.remark, '') AS remark
                FROM members mb
                LEFT JOIN ledger_entries e
                    ON e.member_id = mb.id AND e.month_id = ?
                WHERE mb.active = 1
                ORDER BY mb.sr_no, mb.id
                """,
                (month_id,),
            ).fetchall()
            entries = [dict(r) for r in rows]

            loans = conn.execute(
                """
                SELECT l.*, mb.name AS member_name, mb.sr_no AS sr_no
                FROM loans l
                JOIN members mb ON mb.id = l.member_id
                WHERE l.month_id = ?
                ORDER BY mb.sr_no, l.id
                """,
                (month_id,),
            ).fetchall()
            loan_list = [dict(l) for l in loans]

        disbursed_total = sum(
            int(l["amount"]) for l in loan_list if l["status"] in ("APPROVED", "DISBURSED")
        )
        summary = calculate_month_summary(
            entries,
            opening_cash=month["opening_cash"],
            extra_adjustment=month["extra_adjustment"],
            loans_disbursed=disbursed_total,
        )
        return {
            "month": month,
            "settings": self.get_settings(),
            "entries": entries,
            "loans": loan_list,
            "summary": summary,
        }

    def rollover_to_next_month(self, source_month_id: int) -> dict[str, Any]:
        """Close the current month and create the next month carrying balances & new loans forward."""
        sheet = self.get_month_sheet(source_month_id)
        if not sheet:
            raise ValueError("Source month not found.")

        src = sheet["month"]
        next_year = src["year"] + 1 if src["month"] == 12 else src["year"]
        next_month_num = 1 if src["month"] == 12 else src["month"] + 1
        settings = sheet["settings"]
        default_share = int(settings.get("monthly_share", "1000"))

        new_loans_by_member: dict[int, int] = {}
        for loan in sheet["loans"]:
            if loan["status"] in ("APPROVED", "DISBURSED"):
                mid = int(loan["member_id"])
                new_loans_by_member[mid] = new_loans_by_member.get(mid, 0) + int(loan["amount"])

        # Auto-backup snapshot before closing the month or creating the next month
        backup_info = self.create_backup(reason=f"pre-rollover-{src['year']}-{src['month']:02d}")

        next_month = self.create_month(
            year=next_year,
            month=next_month_num,
            opening_cash=sheet["summary"]["closing_cash"],
            meeting_date=src["meeting_date"],
        )

        for entry in sheet["entries"]:
            member_id = int(entry["member_id"])
            added_loan = new_loans_by_member.get(member_id, 0)
            opening_bal = calculate_next_opening_balance(entry["closing_loan_balance"], added_loan)
            orig_loan = (
                int(entry["original_loan_amount"]) + added_loan
                if added_loan > 0
                else (int(entry["original_loan_amount"]) if opening_bal > 0 else 0)
            )
            cum_share = int(entry["total_share"]) + default_share
            self.upsert_entry(
                month_id=next_month["id"],
                member_id=member_id,
                share=default_share,
                original_loan_amount=orig_loan,
                opening_loan_balance=opening_bal,
                repaid_amount=0,
                fine=0,
                opening_credit=int(entry.get("closing_credit") or 0),
                opening_due=int(entry.get("closing_due") or 0),
                total_share=cum_share,
                paid_status="PENDING",
                remark=f"New loan ₹{added_loan:,}" if added_loan > 0 else "",
                auto_calc=True,
            )

        self.update_month(source_month_id, {"status": "CLOSED"})
        sheet_out = self.get_month_sheet(next_month["id"])  # type: ignore[assignment]
        sheet_out["backup"] = backup_info
        return sheet_out

    def _safe_backup_path(self, filename: str) -> Path:
        if not filename or "/" in filename or "\\" in filename or ".." in filename or not filename.endswith(".db"):
            raise ValueError("Invalid backup filename.")
        candidate = (self.backup_dir / filename).resolve()
        if candidate.parent != self.backup_dir.resolve():
            raise ValueError("Invalid backup path.")
        return candidate

    def create_backup(self, reason: str = "manual") -> dict[str, Any]:
        """Save a consistent timestamped SQLite snapshot using the online backup API."""
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        safe_reason = "".join(c if c.isalnum() or c in "-_" else "-" for c in (reason or "manual")).strip("-") or "manual"
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")[:-3]
        stem = self.db_path.stem
        filename = f"{stem}-{ts}-{safe_reason}.db"
        dest = self.backup_dir / filename

        src_conn = sqlite3.connect(str(self.db_path))
        dst_conn = sqlite3.connect(str(dest))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        stat = dest.stat()
        return {
            "filename": filename,
            "reason": safe_reason,
            "size_bytes": stat.st_size,
            "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
        }

    def list_backups(self) -> list[dict[str, Any]]:
        """List saved snapshots newest-first."""
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        prefix = f"{self.db_path.stem}-"
        for p in sorted(self.backup_dir.glob("*.db"), key=lambda x: x.stat().st_mtime, reverse=True):
            stat = p.stat()
            reason = "snapshot"
            name_no_ext = p.stem
            if name_no_ext.startswith(prefix):
                rest = name_no_ext[len(prefix):]
                parts = rest.split("-", 3)
                if len(parts) == 4:
                    reason = parts[3]
            items.append({
                "filename": p.name,
                "reason": reason,
                "size_bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
            })
        return items

    def restore_backup(self, filename: str) -> dict[str, Any]:
        """Restore a snapshot after taking a safety pre-restore backup of current data."""
        snapshot = self._safe_backup_path(filename)
        if not snapshot.exists():
            raise FileNotFoundError(f"Backup not found: {filename}")

        safety = self.create_backup(reason="pre-restore")

        src_conn = sqlite3.connect(str(snapshot))
        dst_conn = sqlite3.connect(str(self.db_path))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        self.init_schema()
        return {"restored": filename, "safety_backup": safety}

    def get_backup_file(self, filename: str) -> Path:
        path = self._safe_backup_path(filename)
        if not path.exists():
            raise FileNotFoundError(f"Backup not found: {filename}")
        return path

    def delete_backup(self, filename: str) -> bool:
        path = self._safe_backup_path(filename)
        if not path.exists():
            return False
        path.unlink()
        return True

    def maybe_run_auto_backup(self, now_epoch: Optional[float] = None) -> Optional[dict[str, Any]]:
        """Create a scheduled auto-backup if due, and prune oldest auto-* snapshots."""
        settings = self.get_settings()
        freq = settings.get("auto_backup_frequency", "daily").strip().lower()
        intervals = {
            "hourly": 3600,
            "daily": 86400,
            "weekly": 7 * 86400,
            "monthly": 30 * 86400,
        }
        interval = intervals.get(freq)
        if not interval:
            return None  # "off" or disabled

        keep = max(1, int(settings.get("auto_backup_keep", "10") or 10))
        now = now_epoch if now_epoch is not None else datetime.now(timezone.utc).timestamp()

        auto_snaps = [b for b in self.list_backups() if b["reason"].startswith("auto-")]
        if auto_snaps:
            latest_path = self.backup_dir / auto_snaps[0]["filename"]
            age = now - latest_path.stat().st_mtime
            if age < interval:
                return None

        created = self.create_backup(reason=f"auto-{freq}")
        # Prune oldest auto-* snapshots beyond `keep`
        auto_after = [b for b in self.list_backups() if b["reason"].startswith("auto-")]
        for stale in auto_after[keep:]:
            self.delete_backup(stale["filename"])
        return created
