"""Factory for the composed society-ledger HTTP request handler."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

from society_ledger.api_common import HandlerMethods
from society_ledger.api_delete import DeleteRoutes
from society_ledger.api_get import GetRoutes
from society_ledger.api_post import PostRoutes
from society_ledger.api_updates import UpdateRoutes
from society_ledger.registry import SocietyRegistry


def make_handler(registry: SocietyRegistry, cors_origin: str = "*"):
    class LedgerHandler(
        HandlerMethods,
        GetRoutes,
        PostRoutes,
        UpdateRoutes,
        DeleteRoutes,
        BaseHTTPRequestHandler,
    ):
        _registry = registry
        _cors_origin = cors_origin
        _sessions_by_society: dict[str, set[str]] = {}
        _sessions_lock = threading.Lock()

    return LedgerHandler
