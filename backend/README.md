# backend

Standalone Python REST API + SQLite backend (**zero external dependencies**, Python 3.9+).

## Run
```bash
PYTHONPATH=src python3 -m society_ledger --db ../data/society.db --port 8080
```

Supports CORS (`--cors-origin`, default `*`) so the separate `frontend/` app can run on any host/port.

## Test
```bash
PYTHONPATH=src python3 -m pytest -v tests
```
