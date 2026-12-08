# MeloReel interface architecture

MeloReel uses a hybrid desktop interface. The application shell and navigation are rendered with locally bundled HTML, CSS and JavaScript inside Qt WebEngine. The existing Music, Cinema, Analytics and Settings workspaces remain native PySide6 widgets while they are migrated in later interface phases.

## Local web shell

The shell assets live in `src/meloreel/ui/web/`:

- `shell.html` provides the semantic navigation structure.
- `tokens.css` defines the shared visual tokens and workspace accent colours.
- `shell.css` defines navigation layout, active states, hover feedback, collapsed navigation and reduced-motion handling.
- `shell.js` handles navigation state and sends workspace requests through Qt WebChannel.
- `home.html`, `home.css` and `home.js` render the Home dashboard, metrics, Continue Watching, recent media and listening activity.

The web assets are loaded from the application installation. The shell does not use a web server, CDN, remote font, remote image, analytics script or internet connection.

## Python bridge and navigation safety

`HtmlNavigationBridge` exposes only three operations: navigate to one of the five supported application pages, toggle the sidebar, and open the existing Command Center. The Python bridge validates page names before emitting navigation requests. The Home dashboard uses a separate `HomeDashboardBridge` for validated workspace navigation, refreshing the read-only dashboard snapshot, and requesting resume, play or open actions using positive catalogue IDs. Neither bridge exposes arbitrary Python evaluation, database access, filesystem access or general-purpose method dispatch to JavaScript.

The HTML document uses a restrictive Content Security Policy. Qt WebEngine is configured to prevent local content from requesting remote resources and to disallow JavaScript-created windows.

Python remains authoritative for application state, navigation, database access, media scanning, playback, analytics, backups and system dialogs. The Home page reads data through `HomeDashboardService`, serializes only display values and catalogue IDs, and creates DOM nodes using text content rather than interpolating database values as HTML. Resume and media actions still flow through the existing MainWindow and Music or Cinema services.

## Distribution

The Windows package includes the HTML, CSS and JavaScript assets plus the Qt WebEngine helper process and resource files. The package build checks those files before creating the installer and portable archive. The application continues to use the same local SQLite database and user-data directories.

## Workspace migration strategy

The navigation shell and Home dashboard are HTML surfaces. Music, Cinema, Analytics and Settings remain native PySide6 widgets at this stage. Later phases can migrate those workspaces individually, keeping Python services and regression coverage behind each workspace.
