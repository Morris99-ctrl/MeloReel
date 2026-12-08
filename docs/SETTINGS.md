# Application settings

MeloReel stores supported preferences in the existing `app_settings` SQLite table. The settings screen supports:

- **Startup section:** Home, Music, Cinema or Analytics. The selected section is opened on the next application launch.
- **Default music volume:** An integer from 0 to 100. Saving applies the volume immediately and uses it on future launches.
- **Automatic database backups:** Enabled by default. MeloReel checks at startup and every six hours while running, and creates an automatic backup when the newest automatic snapshot is at least 24 hours old.
- **Automatic backup retention:** Keep between 1 and 100 automatic backups. The default is 10. Retention removes only older automatic backups. Manual and before-restore safety snapshots are never removed automatically.

## Database backups

The **Database Backups** section is available for file-backed SQLite databases. Choose **Back Up Now** to create a manual snapshot. MeloReel uses SQLite's online backup API, then verifies SQLite integrity, foreign keys and the expected MeloReel tables before listing the backup.

Select a backup and choose **Verify Selected** to repeat the checks. The backup list shows its type, local creation time and file size. Backups are stored in the `backups` folder beside `meloreel.db`.

Choose **Restore Selected** to restore a listed snapshot. MeloReel:

1. Verifies the selected backup before touching the active database.
2. Creates and verifies a separate `before-restore` snapshot of the current database.
3. Copies the selected backup to a staging database and checks it.
4. Checkpoints SQLite's write-ahead log, closes the database connection pool and atomically replaces the active database.
5. Applies any migrations needed by the installed application.
6. Attempts to recover the pre-restore safety snapshot if replacement or migration fails.

Restore is blocked while a Music or Cinema background worker or movie player is active. After a restore attempt, MeloReel closes. Reopen the application to load the restored database and refresh in-memory state. Keep the `before-restore` snapshot until the restored library has been checked.

Backups contain the SQLite database: catalogue metadata, playlists, smart playlists, settings, ratings, collections, listening history and viewing history. The separate artwork cache is not included and can be rebuilt by scanning local media. Original music and movie files are never copied, moved, renamed, edited or deleted by backup or restore.

The legacy migration safety backups named `meloreel-before-alembic-*.sqlite3` remain separate from the managed backup list and are not affected by automatic retention.

## Local storage information

Cinema external subtitle appearance choices are saved automatically in the existing `app_settings` table. This includes text size, placement, text and background colours, background opacity, outline and shadow. The player restores these choices for later movies and sessions; **Reset style** removes the saved subtitle appearance and restores defaults. These preferences are included in normal database backups and require no schema migration.

The Settings screen displays the active database path and current file size. Backup files are stored in the `backups` folder beside the active database under the local MeloReel data directory.

For development and tests, override the data directory with `MELOREEL_DATA_DIR` before starting the application.

Invalid or unknown preference values fall back to defaults. Restoring defaults removes only the preference keys managed by Settings; unrelated application settings are left untouched.

No schema migration is required for backup preferences because they use the existing key/value settings table.
