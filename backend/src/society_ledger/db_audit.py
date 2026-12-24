"""Audit log repository methods."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Optional, Union

from society_ledger.db_common import utc_now


class AuditMethods:
    def _record_audit(
        self,
        conn: sqlite3.Connection,
        actor: str,
        entity_type: str,
        entity_id: Union[str, int],
        entity_label: str,
        action: str,
        old_value: Optional[dict[str, Any]],
        new_value: Optional[dict[str, Any]],
    ) -> None:
        conn.execute(
            """
            INSERT INTO audit_events (
                actor, entity_type, entity_id, entity_label, action,
                old_value, new_value, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                actor or "Local operator",
                entity_type,
                str(entity_id),
                entity_label,
                action,
                json.dumps(old_value, ensure_ascii=False) if old_value is not None else None,
                json.dumps(new_value, ensure_ascii=False) if new_value is not None else None,
                utc_now(),
            ),
        )

    def list_audit_events(self, limit: int = 200) -> list[dict[str, Any]]:
        bounded_limit = max(1, min(int(limit), 500))
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?",
                (bounded_limit,),
            ).fetchall()
        events = []
        for row in rows:
            event = dict(row)
            event["old_value"] = json.loads(event["old_value"]) if event["old_value"] else None
            event["new_value"] = json.loads(event["new_value"]) if event["new_value"] else None
            events.append(event)
        return events
