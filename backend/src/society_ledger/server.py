"""HTTP server lifecycle and periodic backup scheduler."""

from __future__ import annotations

import logging
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from society_ledger.api import make_handler
from society_ledger.exports import (
    _html_escape,
    build_all_csv_export,
    build_all_reports_html,
    build_csv_export,
    build_report_html,
)
from society_ledger.registry import SocietyRegistry
from society_ledger.whatsapp import (
    MONTH_NAMES_EN,
    MONTH_NAMES_MR,
    _build_member_whatsapp_text,
    build_whatsapp_messages,
    build_whatsapp_url,
    normalize_whatsapp_phone,
)

logger = logging.getLogger(__name__)


def start_auto_backup_scheduler(registry: SocietyRegistry, check_interval_seconds: float = 60.0) -> None:
    """Background daemon that periodically runs scheduled auto-backups for every society."""
    import time

    def _loop() -> None:
        while True:
            try:
                for info in registry.list_societies():
                    try:
                        _, db = registry.get(info["id"])
                        db.maybe_run_auto_backup()
                    except Exception:
                        logger.exception("Scheduled backup failed for society %s", info["id"])
            except Exception:
                logger.exception("Scheduled backup cycle failed")
            time.sleep(check_interval_seconds)

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()



def create_server(
    db_path: str | Path,
    host: str = "127.0.0.1",
    port: int = 8080,
    cors_origin: str = "*",
    enable_auto_backup: bool = True,
    auto_create_default: bool = True,
) -> ThreadingHTTPServer:
    registry = SocietyRegistry(db_path, auto_create_default=auto_create_default)
    if enable_auto_backup:
        start_auto_backup_scheduler(registry)
    return ThreadingHTTPServer((host, port), make_handler(registry, cors_origin=cors_origin))
