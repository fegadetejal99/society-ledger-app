"""Command-line entry point to run the standalone society ledger REST API backend."""

from __future__ import annotations

import argparse
from pathlib import Path

from society_ledger import __version__
from society_ledger.db import SocietyDB
from society_ledger.server import create_server


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="society-ledger-api",
        description="Run the standalone SQLite REST API backend for the society ledger app.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--db", default="../data/society.db", help="Path to SQLite database file.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8080, help="API port (default: 8080).")
    parser.add_argument("--cors-origin", default="*", help="Allowed CORS origin (default: *).")
    parser.add_argument(
        "--no-sample-data",
        action="store_true",
        help="Start with an empty database instead of inserting the sample dataset.",
    )
    args = parser.parse_args()

    db_path = Path(args.db)
    auto_create_default = not args.no_sample_data
    if auto_create_default:
        db = SocietyDB(db_path)
        if db.seed_sample_if_empty():
            print(f"Initialized sample dataset in {db_path}")

    server = create_server(
        db_path,
        host=args.host,
        port=args.port,
        cors_origin=args.cors_origin,
        auto_create_default=auto_create_default,
    )
    print(f"Society Ledger API running at http://{args.host}:{args.port} (db: {db_path})")
    print("Serve the separate frontend/ folder on another port (e.g. http://127.0.0.1:3000).")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
