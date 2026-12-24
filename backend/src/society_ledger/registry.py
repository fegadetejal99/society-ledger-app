"""Multi-society registry — manages isolated SQLite databases per society."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from society_ledger.db import SocietyDB

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,48}$")


def slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return base[:40] or "society"


class SocietyRegistry:
    """Maps society IDs to isolated SocietyDB instances.

    - `default` always points to the primary `db_path` (e.g. `data/society.db`).
    - Additional societies live at `<data_dir>/societies/<slug>/society.db`, giving
      every society completely separate members, months, loans, settings, PINs, and backups.
    """

    def __init__(self, default_db_path: str | Path, auto_create_default: bool = True) -> None:
        self.default_db_path = Path(default_db_path)
        self.default_db_path.parent.mkdir(parents=True, exist_ok=True)
        self.societies_dir = self.default_db_path.parent / "societies"
        self.societies_dir.mkdir(parents=True, exist_ok=True)
        self._auto_create_default = auto_create_default
        self._cache: dict[str, SocietyDB] = {}
        if auto_create_default or self.default_db_path.exists():
            self._cache["default"] = SocietyDB(self.default_db_path)

    def _validate_id(self, society_id: str) -> str:
        sid = (society_id or "default").strip().lower()
        if sid == "default":
            return "default"
        if not SLUG_RE.match(sid):
            raise ValueError(f"Invalid society ID: {society_id}")
        return sid

    def get(self, society_id: str = "default") -> tuple[str, SocietyDB]:
        sid = self._validate_id(society_id)
        if sid in self._cache:
            if sid == "default" and not self.default_db_path.exists():
                self._cache.pop("default", None)
                raise FileNotFoundError(f"Society not found: {sid}")
            return sid, self._cache[sid]
        if sid == "default":
            if self.default_db_path.exists():
                db = SocietyDB(self.default_db_path)
                self._cache["default"] = db
                return sid, db
            raise FileNotFoundError(f"Society not found: {sid}")
        db_file = self.societies_dir / sid / "society.db"
        if not db_file.exists():
            raise FileNotFoundError(f"Society not found: {sid}")
        db = SocietyDB(db_file)
        self._cache[sid] = db
        return sid, db

    def list_societies(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []

        def summarize(sid: str, db: SocietyDB, is_default: bool) -> dict[str, Any]:
            settings = db.get_settings()
            members = db.list_members()
            months = db.list_months()
            return {
                "id": sid,
                "name": settings.get("society_name", sid),
                "name_local": settings.get("society_name_local", ""),
                "currency": settings.get("currency", "₹"),
                "member_count": len(members),
                "max_members": int(settings.get("max_members", "0") or 0),
                "month_count": len(months),
                "pin_enabled": db.has_pin(),
                "is_default": is_default,
            }

        if "default" in self._cache and self.default_db_path.exists():
            items.append(summarize("default", self._cache["default"], True))
        if self.societies_dir.exists():
            for child in sorted(self.societies_dir.iterdir()):
                if not child.is_dir():
                    continue
                db_file = child / "society.db"
                if not db_file.exists() or not SLUG_RE.match(child.name):
                    continue
                _, db = self.get(child.name)
                items.append(summarize(child.name, db, False))
        return items

    def create_society(
        self,
        name: str,
        name_local: str = "",
        currency: str = "₹",
        locale: str = "en-IN",
        monthly_share: int = 1000,
        monthly_interest_rate_pct: float = 1.0,
        fine_per_day: int = 10,
        due_day: int = 20,
        default_meeting_day: str = "21",
        max_members: int = 30,
        opening_cash: int = 0,
        start_year: int = 2026,
        start_month: int = 1,
    ) -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Society name is required.")

        base_slug = slugify(clean_name)
        sid = base_slug
        counter = 2
        while sid == "default" or (self.societies_dir / sid).exists():
            sid = f"{base_slug}-{counter}"
            counter += 1

        db_file = self.societies_dir / sid / "society.db"
        db = SocietyDB(db_file)
        db.update_settings({
            "society_name": clean_name,
            "society_name_local": name_local.strip(),
            "currency": currency.strip() or "₹",
            "locale": locale.strip() or "en-IN",
            "monthly_share": str(int(monthly_share)),
            "monthly_interest_rate_pct": str(float(monthly_interest_rate_pct)),
            "fine_per_day": str(int(fine_per_day)),
            "due_day": str(int(due_day)),
            "default_meeting_day": str(default_meeting_day),
            "max_members": str(max(0, int(max_members))),
        })
        db.create_month(
            year=int(start_year),
            month=int(start_month),
            opening_cash=int(opening_cash),
            meeting_date=str(default_meeting_day),
        )
        self._cache[sid] = db
        return next(item for item in self.list_societies() if item["id"] == sid)

    def delete_society(self, society_id: str) -> bool:
        sid = self._validate_id(society_id)
        if sid == "default":
            if self._auto_create_default:
                raise ValueError("Cannot delete the default society.")
            self._cache.pop("default", None)
            deleted = False
            for path in (
                self.default_db_path,
                Path(f"{self.default_db_path}-wal"),
                Path(f"{self.default_db_path}-shm"),
                Path(f"{self.default_db_path}-journal"),
            ):
                if path.exists():
                    path.unlink()
                    deleted = True
            return deleted
        folder = self.societies_dir / sid
        self._cache.pop(sid, None)
        if not folder.exists():
            return False
        shutil.rmtree(folder)
        return True
