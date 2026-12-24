"""Auto-discovering JSON translation pack registry (Registry / Strategy pattern).

Add or replace a backend WhatsApp language by dropping or editing
``locales/whatsapp/<code>.json`` — no Python code changes required.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DEFAULT_LOCALES_DIR = Path(__file__).resolve().parent / "locales" / "whatsapp"
CODE_RE = re.compile(r"^[a-z]{2,8}(?:-[a-z0-9]{2,8})?$")


class TranslationPackRegistry:
    """Loads, validates, and caches JSON translation packs with English fallback.

    Any ``<code>.json`` file placed in ``locales_dir`` is automatically discovered
    and merged onto the base fallback pack (``en.json``), so partial packs remain safe.
    """

    def __init__(
        self,
        locales_dir: str | Path = DEFAULT_LOCALES_DIR,
        fallback_code: str = "en",
    ) -> None:
        self.locales_dir = Path(locales_dir)
        self.fallback_code = fallback_code
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def _discover_files(self) -> dict[str, Path]:
        if not self.locales_dir.exists():
            return {}
        found: dict[str, Path] = {}
        for path in sorted(self.locales_dir.glob("*.json")):
            code = path.stem.strip().lower()
            if CODE_RE.match(code):
                found[code] = path
        return found

    def _load_raw(self, code: str, path: Path) -> dict[str, Any]:
        mtime = path.stat().st_mtime
        cached = self._cache.get(code)
        if cached and cached[0] == mtime:
            return cached[1]
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Translation pack {path.name} must be a JSON object.")
        if "months" in data and (not isinstance(data["months"], list) or len(data["months"]) != 13):
            raise ValueError(f"Translation pack {path.name} 'months' must contain 13 entries (index 0 blank).")
        data.setdefault("code", code)
        data.setdefault("label", code.upper())
        self._cache[code] = (mtime, data)
        return data

    def supported_codes(self) -> tuple[str, ...]:
        files = self._discover_files()
        # Keep fallback language first for predictable UI ordering
        ordered = [self.fallback_code] if self.fallback_code in files else []
        ordered.extend(code for code in sorted(files) if code != self.fallback_code)
        return tuple(ordered)

    def get_pack(self, code: str) -> dict[str, Any]:
        files = self._discover_files()
        base: dict[str, Any] = {}
        if self.fallback_code in files:
            base = dict(self._load_raw(self.fallback_code, files[self.fallback_code]))
        norm = (code or self.fallback_code).strip().lower()
        if norm not in files or norm == self.fallback_code:
            return base
        merged = dict(base)
        merged.update(self._load_raw(norm, files[norm]))
        return merged

    def list_languages(self) -> list[dict[str, str]]:
        return [
            {"code": code, "label": str(self.get_pack(code).get("label", code))}
            for code in self.supported_codes()
        ]


default_whatsapp_locales = TranslationPackRegistry()
