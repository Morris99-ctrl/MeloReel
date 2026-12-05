"""Rehearse a MeloReel database migration on a disposable SQLite copy.

The source database is opened only to make a consistent SQLite online backup.
All schema migration work happens on the new copy. This script never calls
Database.initialize() on the source database.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from meloreel.database.connection import Database


def default_database_path() -> Path:
    """Return the default per-user Windows MeloReel database path."""
    import os

    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / "MeloReel" / "meloreel.db"


def sqlite_snapshot(source: Path, destination: Path) -> None:
    """Create and validate a consistent SQLite snapshot, including committed WAL data."""
    source_connection = sqlite3.connect(
        f"file:{source.as_posix()}?mode=ro",
        uri=True,
        timeout=30,
    )
    destination_connection = sqlite3.connect(str(destination), timeout=30)
    try:
        source_connection.backup(destination_connection)
        result = destination_connection.execute("PRAGMA quick_check").fetchone()
        if result is None or result[0] != "ok":
            raise RuntimeError(f"Source snapshot failed SQLite quick_check: {result!r}")
        destination_connection.commit()
    finally:
        destination_connection.close()
        source_connection.close()


def table_row_counts(database_path: Path) -> dict[str, int]:
    """Return row counts for all application tables in a SQLite database."""
    connection = sqlite3.connect(str(database_path), timeout=30)
    try:
        table_names = [
            str(row[0])
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name NOT LIKE 'sqlite_%'
                  AND name <> 'alembic_version'
                ORDER BY name
                """
            ).fetchall()
        ]
        counts: dict[str, int] = {}
        for table_name in table_names:
            safe_name = table_name.replace('"', '""')
            counts[table_name] = int(
                connection.execute(f'SELECT COUNT(*) FROM "{safe_name}"').fetchone()[0]
            )
        return counts
    finally:
        connection.close()


def database_checks(database_path: Path) -> dict[str, Any]:
    """Run SQLite integrity and foreign-key checks after migration."""
    connection = sqlite3.connect(str(database_path), timeout=30)
    try:
        integrity = connection.execute("PRAGMA quick_check").fetchone()
        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        version_table_exists = connection.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type = 'table' AND name = 'alembic_version'
            """
        ).fetchone() is not None
        revision = None
        if version_table_exists:
            row = connection.execute(
                "SELECT version_num FROM alembic_version"
            ).fetchone()
            revision = row[0] if row else None
        return {
            "integrity_check": integrity[0] if integrity else None,
            "foreign_key_errors": len(foreign_key_errors),
            "alembic_revision": revision,
        }
    finally:
        connection.close()


def run_rehearsal(source_path: Path, output_directory: Path) -> Path:
    """Copy the source database, migrate the copy and verify row-count preservation."""
    source = source_path.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"MeloReel database was not found: {source}")

    output = output_directory.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=False)
    rehearsal_database = output / "meloreel-migration-copy.sqlite3"

    print(f"Source database: {source}")
    print(f"Rehearsal copy:  {rehearsal_database}")
    print("Creating a consistent SQLite snapshot...")
    sqlite_snapshot(source, rehearsal_database)

    before_counts = table_row_counts(rehearsal_database)
    print(f"Found {len(before_counts)} existing application tables.")

    print("Applying Alembic migrations to the copy only...")
    database = Database.from_path(rehearsal_database)
    try:
        database.initialize()
    finally:
        database.close()

    after_counts = table_row_counts(rehearsal_database)
    checks = database_checks(rehearsal_database)

    count_changes = {
        table: {
            "before": count,
            "after": after_counts.get(table, 0),
        }
        for table, count in before_counts.items()
        if after_counts.get(table, 0) != count
    }

    report = {
        "source_database": str(source),
        "rehearsal_database": str(rehearsal_database),
        "created_at_utc": datetime.now(UTC).isoformat(),
        "existing_table_counts_before": before_counts,
        "existing_table_counts_after": {
            table: after_counts.get(table, 0) for table in before_counts
        },
        "new_tables": sorted(set(after_counts) - set(before_counts)),
        "row_count_changes": count_changes,
        "database_checks": checks,
        "passed": (
            not count_changes
            and checks["integrity_check"] == "ok"
            and checks["foreign_key_errors"] == 0
            and checks["alembic_revision"] is not None
        ),
    }

    report_path = output / "migration-rehearsal-report.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print()
    print(f"Report saved to: {report_path}")
    if not report["passed"]:
        raise RuntimeError(
            "Migration rehearsal did not pass. The original database is unchanged. "
            f"Inspect the rehearsal copy and report at: {output}"
        )
    print("PASS: the copied database migrated and retained all existing table row counts.")
    print("The original database was not migrated or modified by this script.")
    return report_path


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Rehearse MeloReel's Alembic migration on a separate copy of the "
            "current SQLite database. The source database is never migrated."
        )
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=default_database_path(),
        help="Source database path (defaults to %%LOCALAPPDATA%%/MeloReel/meloreel.db).",
    )
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=None,
        help="New directory for the copied database and report.",
    )
    args = parser.parse_args()

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output = args.output_directory or (
        args.database.expanduser().resolve().parent
        / "migration-rehearsals"
        / f"rehearsal-{timestamp}"
    )

    try:
        run_rehearsal(args.database, output)
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
