from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

class BackupMethods:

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
