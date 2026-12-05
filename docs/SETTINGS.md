# Application settings

MeloReel stores supported preferences in the existing `app_settings` SQLite table. The settings screen currently supports:

- **Startup section:** Home, Music, Cinema or Analytics. The selected section is opened on the next application launch.
- **Default music volume:** An integer from 0 to 100. Saving applies the volume immediately and uses it on future launches. The player bar can still change the volume during a session.

The settings screen also displays the active database path and its current file size to help with local troubleshooting. It does not move, rename, edit or delete media files.

Invalid or unknown stored values fall back to the application defaults. Restoring defaults removes only the preference keys managed by this screen; unrelated application settings are left untouched.

No schema migration is required because these preferences use the existing key/value settings table.
