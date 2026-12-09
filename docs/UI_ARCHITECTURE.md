# MeloReel interface architecture

MeloReel uses a hybrid desktop interface. The application shell, Home dashboard and Music Studio are rendered with locally bundled HTML, CSS and JavaScript inside Qt WebEngine. The Music library, Cinema, Analytics and Settings workspaces remain native PySide6 widgets.

## Velvet Vault visual system

The shared design system uses obsidian and plum surfaces with workspace accents: coral for Music, amber for Studio, violet for Cinema and cyan for Analytics. The local token sheet is shared by the navigation shell, Home dashboard and Music Studio. Native PySide6 workspaces use the same semantic palette through the central Qt stylesheet. The persistent application header exposes the existing Command Center and displays the audio engine that currently owns playback; the indicator is driven by Music, Cinema and Studio playback state signals.

Typography uses system fonts available on the host rather than remote font downloads. Reduced-motion preferences are respected by the bundled web surfaces. No CDN, remote fonts, remote images or web server is introduced.

## Local web assets

The web assets live in `src/meloreel/ui/web/`:

- `shell.html`, `shell.css`, `shell.js` and `tokens.css` provide the semantic navigation structure, shared design tokens, workspace accents and sidebar interactions.
- `home.html`, `home.css` and `home.js` render the Home dashboard, collection metrics, Continue Watching, recent media and listening activity.
- `studio.html`, `studio.css` and `studio.js` render the independent Web Audio Studio console, built-in synthesizer patches, three-band EQ, local-file audition and stereo output meters.

The assets load directly from the application installation. They do not use a web server, CDN, remote fonts, remote images, analytics scripts or internet connection.

## Python bridge and navigation safety

The navigation shell exposes only validated page navigation, sidebar toggling and the existing Command Center. Its bridge accepts the six known application pages. The Home dashboard uses a separate bridge for validated workspace navigation and catalogue actions using positive local database IDs. Studio has a separate narrow bridge for validated navigation and audio-focus notifications. None of these bridges exposes arbitrary Python evaluation, database access, filesystem access or general-purpose method dispatch to JavaScript.

The HTML documents use restrictive Content Security Policies. Qt WebEngine is configured to prevent local content from requesting remote resources and to disallow JavaScript-created windows. Studio additionally permits `blob:` only as a media source so the browser can audition a file the user explicitly selects through its local file picker.

Python remains authoritative for application state, navigation, database access, media scanning, library playback, analytics, backups and system dialogs. The Home page reads through `HomeDashboardService`, serializes display values and catalogue IDs, and renders database values as text. Studio does not access the database or library paths. Its built-in synth and selected local file are processed by a separate Web Audio graph in Chromium.

## WebEngine ownership and shutdown

The navigation shell, Home dashboard and Music Studio each own a `QWebEngineView` and its default `QWebEnginePage`. These views are children of the main window. The main window uses `Qt.WA_DeleteOnClose` so an accepted application close destroys the owner and its child views/pages instead of leaving them alive until Python interpreter teardown. The close path first stops application timers and workers and requests Studio audio shutdown; Qt then destroys the owned WebEngine hierarchy. A UI regression test verifies that all three pages emit `destroyed` when the main window closes.

## Audio ownership

The Music library continues to use the existing Qt Multimedia `PlaybackController`, persistent queue and listening analytics. Studio uses Web Audio for its four built-in synth patches and for temporary local-file audition. The two engines do not share a queue or pretend that Studio's EQ is inserted into Qt Multimedia playback.

When Studio starts, MainWindow pauses an actively playing Music track while preserving its playhead, and pauses Cinema playback. When Music or Cinema starts, Studio is paused. Navigating away from Studio also pauses its audio. Studio file selections remain temporary browser object URLs, are released when replaced or when the Studio page shuts down, and are never copied, imported into the library, modified or recorded in listening analytics.

## Distribution

The Windows package includes every local HTML, CSS and JavaScript asset plus the Qt WebEngine helper process and browser resources. The package build checks the Studio assets as well as the navigation and Home assets before creating the installer and portable archive. Studio uses the browser's bundled Web Audio API and requires no added Python package or database migration.

## Workspace strategy

The navigation shell, Home dashboard and Music Studio are local HTML surfaces. The Music library, Cinema, Analytics and Settings remain native PySide6 widgets, retaining their existing Python services and regression coverage. The persistent top header is a native Qt component so the Command Center and audio ownership status remain connected to the authoritative Python playback controllers.
