# society-ledger-app

Generic, configurable cooperative savings & loan ledger app with **cleanly separated `backend/` (REST API + SQLite) and `frontend/` (standalone static UI)**.

## Project Structure

```text
society-ledger-app/
├── backend/       # Standalone Python REST API + SQLite DB + calculations + backups (zero deps)
│   └── src/society_ledger/loan_history.py # Loan portfolio aggregation
├── frontend/      # Static app shell, configured via frontend/config.js
│   ├── components/ # Reusable page markup
│   ├── css/        # Page-specific styles
│   └── js/         # Page-specific behavior
└── data/          # Local gitignored SQLite database & automatic backup snapshots
```

## Features
- **All parameters configurable** via Settings UI / `PUT /api/settings` (society name, optional local-language name, currency, locale, monthly share, interest %, `opening`/`closing` basis, rounding, `fine_per_day`, due day, meeting day, share plan, reminder footer).
- **Auto late fine by payment date:** `max(0, payment_date - due_date) × fine_per_day` (default `₹10/day`).
- **Advance / Shortfall carry-forward:** dedicated `Credit` and `Due` columns adjust `total_payable` and roll forward into the next month automatically.
- **Member WhatsApp reminders:** member registration requires a mobile number; `Remind now` opens a bilingual, editable payment message in WhatsApp and prompts members with outstanding loans to include their agreed repayment. The treasurer confirms delivery in WhatsApp.
- **Loan portfolio:** the Loans screen shows all-time borrower counts, current status and balance, with each member's formal and ledger-recorded history in a popup, plus this month's requests and disbursements.
- **Treasurer PIN lock (optional):** salted PBKDF2 hash; read-only viewing stays open for members while edits return `403` until unlocked with the PIN. Removing PIN protection requires the current PIN.
- **Auto-backup before rollover + one-click restore:** consistent SQLite snapshots saved in `data/backups/` before every rollover and before every restore.
- **Compact single-screen UI + Shareable A4 PDF & CSV export** for the current month, any back-dated month, or the complete multi-month archive.

## Quick Start / Stop

```bash
./app.sh start     # starts backend (:8080) and frontend (:3000)
./app.sh status    # check if running
./app.sh restart   # restart both
./app.sh stop      # stops both cleanly
```

Open **http://127.0.0.1:3000** (override ports or DB with `BACKEND_PORT=... FRONTEND_PORT=... DB_PATH=... ./app.sh start`).

## Run Manually (Two Separate Processes)

```bash
./app.sh start     # starts backend (:8080) and frontend (:3000)
./app.sh status    # check if running
./app.sh restart   # restart both
./app.sh stop      # stops both cleanly
```

Open **http://127.0.0.1:3000** (override ports or DB with `BACKEND_PORT=... FRONTEND_PORT=... DB_PATH=... ./app.sh start`).

## Run Manually (Two Separate Processes)

**1. Start the Backend API (`:8080`)**
```bash
cd backend
PYTHONPATH=src python3 -m society_ledger --db ../data/society.db --port 8080
```

**2. Start the Frontend UI (`:3000`)**
```bash
cd frontend
python3 -m http.server 3000
```

Open **http://127.0.0.1:3000** (change `frontend/config.js` if the API runs on another URL).

## Run Backend Tests
```bash
cd backend
PYTHONPATH=src python3 -m pytest -v tests
```
