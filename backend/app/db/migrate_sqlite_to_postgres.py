"""One-way, transactional SQLite to PostgreSQL onboarding utility.

This tool never reads the configured workstation database implicitly: --source
is mandatory. Session tokens and failed-login throttle rows are intentionally
excluded so a new server starts with no portable authenticated sessions.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from pathlib import Path
from typing import Iterable


TABLES = (
    "schema_version",
    "patients",
    "examination_templates",
    "users",
    "reports",
    "audio_recordings",
    "structured_findings",
    "unassigned_findings",
    "report_revisions",
    "app_settings",
)
EXCLUDED_SECURITY_TABLES = ("user_sessions", "login_attempts")


def _sqlite_tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _postgres_columns(conn, table: str) -> list[str]:
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position",
        (table,),
    ).fetchall()
    return [row[0] for row in rows]


def _count(conn, table: str, postgres: bool = False) -> int:
    row = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()
    return int(row[0])


def migrate(source: Path, destination_url: str, dry_run: bool = False) -> dict:
    source = source.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"SQLite source does not exist: {source}")
    if source.name.lower() == "sonovoice.db" and source.parent.name.lower() == "data":
        raise ValueError("Refusing the conventional live database path; migrate a copied fixture instead.")
    if not destination_url.startswith(("postgresql://", "postgresql+psycopg://")):
        raise ValueError("Destination must be an explicit PostgreSQL URL.")

    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError("Install project requirements to use the PostgreSQL migration utility.") from exc

    psycopg_url = destination_url.replace("postgresql+psycopg://", "postgresql://", 1)
    source_conn = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    source_conn.row_factory = sqlite3.Row
    destination = psycopg.connect(psycopg_url)
    report = {"dry_run": dry_run, "tables": {}, "excluded_security_tables": list(EXCLUDED_SECURITY_TABLES)}
    try:
        source_tables = _sqlite_tables(source_conn)
        for table in TABLES:
            if table not in source_tables:
                raise RuntimeError(f"Required source table is missing: {table}")
            destination_columns = _postgres_columns(destination, table)
            if not destination_columns:
                raise RuntimeError(f"Destination schema is missing table: {table}")
            source_columns = [row[1] for row in source_conn.execute(f'PRAGMA table_info("{table}")')]
            if set(source_columns) != set(destination_columns):
                missing = sorted(set(source_columns) - set(destination_columns))
                extra = sorted(set(destination_columns) - set(source_columns))
                raise RuntimeError(f"Schema mismatch for {table}; missing={missing}, extra={extra}")

            before_source = _count(source_conn, table)
            before_destination = _count(destination, table, postgres=True)
            if table == "schema_version" and before_destination:
                source_versions = {row["version"] for row in source_conn.execute("SELECT version FROM schema_version").fetchall()}
                destination_versions = {row[0] for row in destination.execute("SELECT version FROM schema_version").fetchall()}
                if source_versions != destination_versions:
                    raise RuntimeError(f"Schema version mismatch; source={sorted(source_versions)}, destination={sorted(destination_versions)}")
                report["tables"][table] = {"source": before_source, "destination_before": before_destination, "destination_after": before_destination}
                continue
            rows = source_conn.execute(f'SELECT * FROM "{table}"').fetchall()
            if rows:
                quoted_columns = ", ".join(f'"{column}"' for column in source_columns)
                placeholders = ", ".join(["%s"] * len(source_columns))
                sql = f'INSERT INTO "{table}" ({quoted_columns}) VALUES ({placeholders})'
                with destination.cursor() as cursor:
                    cursor.executemany(sql, [tuple(row[column] for column in source_columns) for row in rows])
            after_destination = _count(destination, table, postgres=True)
            if after_destination - before_destination != before_source:
                raise RuntimeError(f"Row-count verification failed for {table}")
            report["tables"][table] = {
                "source": before_source,
                "destination_before": before_destination,
                "destination_after": after_destination,
            }

        if dry_run:
            destination.rollback()
        else:
            destination.commit()
        report["committed"] = not dry_run
        return report
    except Exception:
        destination.rollback()
        raise
    finally:
        destination.close()
        source_conn.close()


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Path to a copied/test SQLite database")
    parser.add_argument("--destination-url", default=os.environ.get("SONOVOICE_DATABASE_URL"), help="PostgreSQL URL; prefer SONOVOICE_DATABASE_URL")
    parser.add_argument("--dry-run", action="store_true", help="Insert and verify inside a transaction, then roll it back")
    args = parser.parse_args(argv)
    if not args.destination_url:
        parser.error("--destination-url or SONOVOICE_DATABASE_URL is required")
    result = migrate(args.source, args.destination_url, dry_run=args.dry_run)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
