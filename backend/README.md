# backend

Standalone Python REST API + SQLite backend (**zero external dependencies**, Python 3.9+).

## Run
```bash
PYTHONPATH=src python3 -m society_ledger --db ../data/society.db --port 8080 --no-sample-data
```

Use `--no-sample-data` to keep a fresh database empty.
Supports CORS (`--cors-origin`, default `*`) so the separate `frontend/` app can run on any host/port.
API responses are not cached and include basic anti-sniffing, frame, and referrer-policy headers. Scheduled backup failures are logged to the server's standard error output.

## Modules

- `api.py` composes the handler from shared helpers and method-specific route modules in `api_*.py`; `server.py` owns startup and the backup scheduler.
- `db.py` exposes `SocietyDB`, composed from member, entry, month, loan, and backup repository mixins in `db_*.py`.
- `csv_exports.py`, `reports.py`, `whatsapp.py`, and `loan_history.py` contain export, reminder, and loan-history logic. `exports.py` remains a compatibility facade.

## Test
```bash
PYTHONPATH=src python3 -m pytest -v tests
```
