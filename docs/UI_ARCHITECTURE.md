# MeloReel interface architecture

MeloReel uses one locally bundled Velvet Vault interface for all six workspaces: Home, Music, Cinema, Studio, Analytics and Settings. The interface is hosted by one `QWebEngineView` in `MainWindow`; the former multi-page native widget interface is no longer launched or included as web assets in the Windows package.

## Local web assets

The active interface assets live in `src/meloreel/ui/web/`:

- `app.html` defines the workspace layout and desktop content-security policy.
- `vault.css` contains the shared obsidian/plum styling, workspace accents, motion and responsive layouts.
- `app.js` renders workspace data, handles interactions and connects to the Python bridge.

All assets load from the application installation. No web server, CDN, remote fonts, remote images or internet connection is required. Reduced-motion preferences are respected by the web UI.

## Python bridge and trust boundaries

`VaultBridge` exposes narrow, typed Qt WebChannel slots for validated workspace navigation, positive catalogue IDs, playback controls, folder scans, analytics, preferences, subtitle appearance and backup actions. JavaScript cannot evaluate Python or issue arbitrary database, filesystem or shell operations. Python remains authoritative for library state, playback, scanning, analytics, dialogs and backups.

The HTML uses a restrictive Content Security Policy and the WebEngine disables local-to-remote requests and JavaScript-created windows. The interface currently uses authored inline event handlers, so the script policy explicitly permits them. Dynamic string arguments embedded in generated handlers are JSON-encoded and HTML-escaped; dynamic display content is HTML-escaped or assigned as text. External resources and scripts remain blocked.

Studio uses Web Audio for its built-in synth and temporary local-file audition. The browser only receives a user-selected file through its local file picker; generated object URLs are released when the audition changes or the view shuts down. Studio audio does not alter source files or enter the music library.

## Ownership and shutdown

The main window owns one WebEngine view and its default page. `Qt.WA_DeleteOnClose` ensures the page and view are destroyed when the window closes. Studio audio is stopped and its temporary media resources are released during shutdown.

## Audio and playback

Music playback continues to use the existing Qt Multimedia `PlaybackController`, persisted queue and listening analytics. Studio uses a separate Web Audio engine; the two do not share a queue or imply that Studio EQ is inserted into music playback. Starting Studio pauses active music while preserving the resume checkpoint, and navigating away from Studio stops its audio. Cinema playback remains in its dedicated player dialog and pauses music before taking audio focus.

## Distribution

The Windows package includes only `app.html`, `vault.css` and `app.js` for the active interface, together with the Qt WebEngine helper process and browser resources. The build script checks these exact assets before creating the installer and portable archive.
