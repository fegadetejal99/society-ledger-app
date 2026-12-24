"""Shared request, response, and authentication helpers."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlparse

from society_ledger.db import SocietyDB


class HandlerMethods:
    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", self._cors_origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Treasurer-Token, X-Society-Id")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")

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
        return self._registry.get(raw_id)

    def _sessions(self, sid: str) -> set[str]:
        with self._sessions_lock:
            return self._sessions_by_society.setdefault(sid, set())

    def _is_unlocked(self, sid: str, db: SocietyDB) -> bool:
        if not db.has_pin():
            return True
        token = self.headers.get("X-Treasurer-Token", "")
        with self._sessions_lock:
            return token in self._sessions_by_society.get(sid, set())

    def _require_treasurer(self, sid: str, db: SocietyDB) -> bool:
        if self._is_unlocked(sid, db):
            return True
        self._send_json(403, {"error": "Read-only mode. Unlock with Treasurer PIN to edit."})
        return False

    def _audit_actor(self, db: SocietyDB) -> str:
        return "Treasurer (PIN unlocked)" if db.has_pin() else "Local operator"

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

    def log_message(self, _format: str, *_args: Any) -> None:
        return
