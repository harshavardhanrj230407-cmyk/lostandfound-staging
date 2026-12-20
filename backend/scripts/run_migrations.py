"""Idempotent PostgreSQL migration runner for FindIt deploys.

Tracks applied SQL files in `schema_migrations` so migrations run once and are
safe to invoke on every deployment.

Usage:
    FINDIT_DATABASE_URL="postgresql://..." python backend/scripts/run_migrations.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = REPO_ROOT / "db" / "migrations"


def main() -> int:
    db_url = os.environ.get("FINDIT_DATABASE_URL", "").strip()
    if not db_url:
        print("ERROR: FINDIT_DATABASE_URL is required.", file=sys.stderr)
        return 2
    if db_url.lower().startswith("sqlite"):
        print("SQLite schema initializes automatically on startup; skipping PostgreSQL migrations.")
        return 0
    if not db_url.lower().startswith(("postgresql://", "postgres://")):
        print("ERROR: Unsupported database scheme for PostgreSQL migrations.", file=sys.stderr)
        return 2

    if not MIGRATIONS_DIR.is_dir():
        print(f"ERROR: Migrations directory not found: {MIGRATIONS_DIR}", file=sys.stderr)
        return 2

    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migration_files:
        print("No migration files found.")
        return 0

    import psycopg

    with psycopg.connect(db_url, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            conn.commit()

            cur.execute("SELECT version FROM schema_migrations")
            applied = {row[0] for row in cur.fetchall()}

            for mig in migration_files:
                version = mig.name
                if version in applied:
                    print(f"SKIP: {version} (already applied)")
                    continue
                sql = mig.read_text(encoding="utf-8")
                print(f"APPLY: {version}")
                cur.execute(sql)
                cur.execute(
                    "INSERT INTO schema_migrations (version) VALUES (%s)",
                    (version,),
                )
                conn.commit()
                print(f"OK: {version}")

    print("All migrations are up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
