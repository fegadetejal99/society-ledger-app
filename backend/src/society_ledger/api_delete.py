"""Delete HTTP routes for societies, loans, and backups."""

from __future__ import annotations

from urllib.parse import unquote


class DeleteRoutes:
    def do_DELETE(self) -> None:
        parts = self._route_parts()
        if len(parts) == 3 and parts[:2] == ["api", "societies"]:
            target_id = unquote(parts[2])
            try:
                resolved_id, target_db = self._registry.get(target_id)
            except FileNotFoundError:
                self._send_json(404, {"deleted": False})
                return
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            if not self._require_treasurer(resolved_id, target_db):
                return
            try:
                ok = self._registry.delete_society(resolved_id)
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
            ok = db.delete_loan(int(parts[2]), actor=self._audit_actor(db))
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
