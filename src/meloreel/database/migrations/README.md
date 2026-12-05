# Database migrations

Alembic migrations live beside the database package so they are available in both editable development installs and packaged application builds.

## Runtime behaviour

Database.initialize() automatically upgrades a new or already-managed database to the latest migration.

A database created by a pre-Alembic MeloReel release is handled as a legacy adoption:

1. A file-backed SQLite database is copied with SQLite's online backup API to <database directory>/backups/ before any schema changes.
2. The current ORM tables are created if they are absent.
3. The small set of known pre-Alembic genre columns is repaired.
4. Required model tables and columns are checked.
5. Only after validation succeeds is the 0001_initial_schema baseline stamped into alembic_version.

A database with unrecognised structural differences is not stamped. Startup raises an actionable error and leaves the pre-migration backup available. Never delete that backup until the database has been inspected and the application has been verified.

## Rehearse an upgrade using an existing database copy

Close MeloReel, activate the project's virtual environment, and install the current branch in editable mode if it is not already installed:

    python -m pip install -e ".[dev]"

Run the rehearsal from the repository root:

    python scripts/rehearse_database_migration.py

The default source is %LOCALAPPDATA%\\MeloReel\\meloreel.db. To use another source path:

    python scripts/rehearse_database_migration.py --database "D:\\path\\to\\meloreel.db"

The script opens the source with SQLite query-only mode and uses SQLite's online backup API to create a separate rehearsal copy. It applies migrations only to that copy, compares row counts for all tables that existed before migration, and runs SQLite integrity and foreign-key checks. The copied database and a JSON report are retained under the source database's migration-rehearsals directory.

A successful rehearsal does not migrate the real database. It only demonstrates that the current source snapshot can be adopted by the branch. Do not manually replace your real database with the rehearsal copy.

## Creating a future revision

Create a new revision from the repository root:

    alembic -c alembic.ini revision -m "describe the schema change"

Edit the generated revision explicitly. Autogenerate can be useful for drafting a diff, but every operation must be reviewed, especially SQLite table rebuilds, data transformations, foreign keys and indexes.

Run the migration against a disposable development database:

    alembic -c alembic.ini upgrade head

The checked-in alembic.ini points to a local development database. Do not point manual migration commands at a user's live database. Normal application startup uses the actual per-user database path and applies migrations through the Database manager.

## Cinema architecture boundary

The baseline records the Cinema tables that exist in v0.6.0. It does not freeze or complete the Cinema architecture. Future work on movie identity, multiple video files per title, editions, series/episodes, metadata providers, artwork variants, subtitles or viewing analytics must be designed first and introduced through focused, versioned revisions. Do not retrofit those future concepts into the baseline.

## Rollback warning

The baseline downgrade drops the initial application tables and therefore destroys their data. It is intended only for disposable development databases. For user databases, take and verify a backup before any manual downgrade, and prefer a forward corrective migration.
