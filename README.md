# MeloReel

**Your entertainment. Your collection. Your universe.**

MeloReel is an offline-first Windows desktop application for managing a personal music and movie collection. The current release (0.6.0) includes a local cinema library and video player, the music library and playback engine, an independent Web Audio Studio for synth and local-file audition, and optional offline AI genre classification. You can play tracks from the library, control playback from a persistent bottom player, seek, adjust volume, use shuffle and repeat modes, inspect the playback queue, and create, populate, play and delete local playlists. Playlist membership and ordering are stored in SQLite. The application remains offline-first and does not edit, rename, move or delete original media files.

The library scanner registers folders, extracts embedded metadata, normalises existing genre tags, caches embedded cover art and builds a searchable local catalogue. It detects the actual media container from file signatures, not only from filename extensions. It reads MPEG-4 `mdhd`/`mvhd` duration values for AAC/MP4 audio (including DASH-style files that may have a misleading `.mp3` extension), counts MPEG audio frames for MP1/MP2/MP3, and uses a conservative `Artist - Title` filename fallback when embedded artist/title tags are absent.

## Current status

- [x] Reproducible Windows installer and portable ZIP packaging
- [x] PySide6 desktop application shell with a locally bundled HTML/CSS navigation interface
- [x] Persisted startup-section and default music-volume preferences
- [x] HTML Home dashboard with collection totals, recent additions, listening activity and movie resume actions
- [x] Local Web Audio Studio with four synth patches, three-band EQ, stereo metering and temporary local-file audition
- [x] Local SQLite database and application logging
- [x] Verified manual and automatic database backups with restore safeguards
- [x] Automated unit and UI tests
- [x] Music folder registration and background scanning
- [x] Incremental scanning using file size and modification time
- [x] Metadata extraction with TinyTag
- [x] Independent MPEG frame-count duration validation for MP1/MP2/MP3
- [x] ISO-BMFF/MP4 container sniffing independent of filename extension
- [x] MPEG-4 audio-track duration extraction for MP4/M4A/DASH AAC files
- [x] Display actual detected audio container/codec when extension is misleading
- [x] Conservative `Artist - Title` filename fallback for missing tags
- [x] Existing database schema upgrade and metadata-pipeline reindex
- [x] Artist, album, track and genre catalogue tables
- [x] Embedded artwork cache
- [x] Genre tag normalisation and multi-genre assignments
- [x] Qt Multimedia local audio playback controller
- [x] Persistent bottom playback bar across application sections
- [x] Play, pause, previous, next, seek and volume controls
- [x] Shuffle and repeat-off/repeat-all/repeat-one modes
- [x] Playback queue inspection and track selection
- [x] Persistent SQLite playlists with create/add/play/delete operations
- [x] Qt 64-bit playback position/duration signal compatibility
- [x] Playback-aware listening analytics and monthly reports
- [x] Optional offline ML genre classification for tracks without embedded genre tags
- [x] Contextual Music library command menus with playlist actions kept inside the Playlist tab
- [x] Movie-folder registration and background scanning
- [x] Filename and local Kodi-style NFO metadata extraction
- [x] Local poster discovery and content-addressed artwork caching
- [x] Movie search, Continue Watching, watchlist and personal ratings
- [x] Local video playback with seek, volume, fullscreen, resume and 0.5× to 2× speed presets
- [x] Cinema video-track quality selection, Fit/Fill display modes and streamlined subtitle-style controls
- [x] Embedded subtitle-track selection, external SRT overlay, synchronization, appearance and positioning controls
- [x] Automatically saved external subtitle appearance preferences restored across player sessions
- [x] Durable watch sessions, viewing progress and crash recovery
- [x] Local Cinema recommendations based on ratings, genres and watch history
- [x] Read-only Cinema library audit for missing or changed files, incomplete metadata and broken poster references, with CSV reports
- [x] Custom Cinema collections with editable descriptions, ordered membership and in-collection search
- [x] Collection completion, availability, watch-session and viewing-time summaries
- [x] Collection sorting by name, recent additions, size, watch time and completion progress

## Requirements

- Windows 10 or Windows 11 (64-bit)
- Python 3.14.x
- Internet access for the initial dependency installation only

The application itself is designed to work offline. Its database and artwork cache are stored in the current user's local application-data directory, not inside the Git repository.

## Windows distribution

Windows builds are produced by the **Windows Packages** workflow. It creates a per-user installer and a portable ZIP for 64-bit Windows. The installer stores application data in `%LOCALAPPDATA%\MeloReel` and does not remove that data when the application is upgraded or uninstalled. The portable launcher stores its database, artwork, logs and backups in a `Data` folder beside the extracted application. See [docs/WINDOWS_DISTRIBUTION.md](docs/WINDOWS_DISTRIBUTION.md) for installation, upgrade, backup and codec details.

## Setup (Windows PowerShell)

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

For optional local AI genre classification, install the larger inference dependencies separately:

```powershell
python -m pip install -e ".[dev,genre-ai]"
```

If PowerShell blocks virtual-environment activation, allow it for the current terminal session:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## Run MeloReel

```powershell
python -m meloreel
```

## Run tests

```powershell
python -m pytest -q
```

## Interface architecture

MeloReel uses one locally bundled Velvet Vault interface for Home, Music, Cinema, Studio, Analytics and Settings. It is embedded in Qt WebEngine and connected to the Python application through a validated Qt WebChannel bridge; the Python services remain authoritative for media, playback, analytics, preferences and backups. No web server, CDN or remote web asset is required. See [docs/UI_ARCHITECTURE.md](docs/UI_ARCHITECTURE.md) for bridge, content-security and packaging details.

## Home dashboard

The Home workspace uses the local HTML interface, with collection metric cards, a Continue Watching area, recently added music and movies, and recent listening activity. Action buttons route back through the existing Python Music and Cinema playback flows.

Open **Home** for available track, artist, album, movie and playlist counts, registered library-folder totals, recently added music and movies, and recent listening sessions. Select a recently added track and choose **Play selected** to start it through the shared Music queue, or select a recently added movie and choose **Open in Cinema** to view its details. Select an available row in recent listening activity and choose **Play again** (or double-click it) to replay the track through the shared Music queue. Unavailable source tracks remain visible in history but cannot be replayed. **Continue Watching** lists available unfinished movies with saved progress, remaining runtime when known, and a direct Resume action. The dashboard refreshes when you return to Home or use its **Refresh** button. Its data comes from the local catalogue; it does not trigger scans or modify media files. Resuming a movie uses Cinema's existing player and watch tracker. See [docs/HOME_DASHBOARD.md](docs/HOME_DASHBOARD.md) for count, resume and history rules.

## Music library workflow

1. Open the **Music** section.
2. Select **Add Music Folder** and choose a folder containing your audio files.
3. MeloReel scans supported files in a background worker.
4. The catalogue shows title, artist, album, embedded genre tags, duration and format. Use the search field to match titles, artists, albums, genres, codecs or file paths, then narrow the results with the genre filter. Track sorting applies to the filtered results, and playback follows the visible track list.
5. Select **Scan Selected** to refresh that library later.
6. Select one or more tracks and choose **Play Selected**, or double-click a track. MeloReel plays forward through the visible library queue. Use **Add to Queue** to append selected tracks without interrupting playback, or **Play Next** to insert them immediately after the current track.
7. Use the bottom player to pause/resume, skip, seek, adjust volume, shuffle and change repeat mode. Open **Queue** to move tracks up or down, remove individual items, clear the queue or start playback from a selected position. Removing the current track advances to the next queued track when possible.
8. Create a playlist, select tracks, choose **Add Selected**, then use **Play Playlist**. Deleting a playlist does not delete audio files.

Library maintenance commands are grouped under **Library Tools**. Optional local genre-model setup and classification are under **Genre AI**. Playlist editing and import/export/backup actions are available inside the **Playlist** tab, keeping the main Music browsing controls focused on the selected library and playback.

The scanner and playback engine do not move, rename, rewrite or delete source audio files. It stores a path and extracted metadata in SQLite. Unchanged files are skipped on later scans by comparing file size, modification timestamp and metadata-pipeline version. When extraction logic changes, the next scan automatically re-indexes old records once without requiring deletion of the database. Files that disappear from a successfully scanned folder are marked unavailable rather than deleted from the database.

MeloReel remembers the last selected music folder, search text, genre filter and browse tab on this computer. Use **Reset Filters** to clear search and genre filters and return to Tracks. Search and genre indexes are prepared when a folder is loaded, artwork icons are cached for the current Music page, and table redraws are batched to keep repeated browsing work lighter for larger collections.

Folder roots may not overlap. Register one parent folder or its subfolders, not both, to avoid duplicate library ownership.


## Relocating a library folder

When a registered music or movie folder has moved to another drive or directory, select it in the library folder selector and choose **Relocate Folder**. Select the destination root that contains the same relative folder and file structure, then confirm. MeloReel updates its registered root and indexed paths while preserving the existing track or movie IDs, playlists, ratings, watch history, collections and analytics.

Relocation changes only MeloReel's database paths. It never moves, renames, edits or deletes source media. Files found at their expected relative paths are marked available. Files that are not found remain in the catalogue as unavailable. A file whose size changed is left for the next scan to re-index.

After relocating, choose **Scan Selected** to discover newly added media and refresh changed metadata. The destination must be a separate folder that does not overlap another registered library of the same type. Keep the internal subfolder and filename structure unchanged. If no indexed media files are found at the expected relative paths, MeloReel rejects the relocation and leaves the original registration unchanged. Relocation matches by relative path and supported extension; it does not hash or verify the contents of large media files. If the internal structure or filenames changed, use a normal scan and review the resulting unavailable entries rather than assuming they were matched.

See [docs/LIBRARY_RELOCATION.md](docs/LIBRARY_RELOCATION.md) for the full workflow and safeguards.

## Cinema library workflow

1. Open **Cinema** and choose **Add Movie Folder**.
2. MeloReel scans supported local video extensions in the selected directory tree.
3. It reads title/year from filenames and optional local Kodi-style `.nfo` metadata (title, year, runtime, plot and genres).
4. It looks for local poster sidecars such as `<movie filename>-poster.jpg`, `poster.jpg`, `folder.jpg` and `cover.jpg`, then caches valid artwork inside MeloReel.
5. Select a movie and choose **Play movie**. Playback opens in a separate video window; the persistent music player remains available and pauses while movie audio is playing.
6. Use the player controls to seek, change volume and playback speed, preserve audio pitch where the media backend supports it, and enter fullscreen. Select an available video track by resolution and choose **Fit** or **Fill / Crop**; available resolutions depend on the media backend and file. Switch between embedded audio tracks, select embedded subtitles or load an external `.srt` subtitle file. Adjust external subtitle timing with **Sync**, and use **Subtitles & Style** to change text and background colours, text size, background opacity and placement, plus outline and shadow effects. Appearance choices are saved automatically and restored in later player sessions; **Reset style** clears the saved choices.
7. The movie's last position is saved automatically. Use **Continue Watching** to find unfinished movies, with elapsed time and percentage progress. The detail panel shows the saved resume point and remaining runtime when known. Manage your watchlist, watched state and personal 0–10 rating; **Watch history** shows prior sessions.
8. Choose **Audit Library** to inspect indexed movie files, metadata and local poster references. Review findings in the dialog or export them as CSV. The audit is read-only, does not hash video content and never edits original files.

Cinema metadata lookup is local-only in this release. It does not contact TMDB or IMDb. Runtime can be read from NFO or learned from Qt Multimedia after first playback. Actual codec support depends on the FFmpeg backend bundled with the installed Qt runtime.

See [docs/CINEMA_ENGINE.md](docs/CINEMA_ENGINE.md) for supported formats, poster/NFO conventions, subtitle handling and watch-history rules.

## Supported audio formats

The initial scanner recognises MP1, MP2, MP3, MP4/M4A, WAV, OGG/OGA, Opus, FLAC, WMA, AIFF and ASF extensions. Actual readability depends on TinyTag's parser and the integrity of each file. A damaged or unsupported file is logged and skipped without stopping the rest of the scan.

TinyTag is used to read common tags and embedded artwork. Duration probing is content-aware: MeloReel first checks for an ISO-BMFF/MP4 signature and reads the audio track's `mdhd` duration (falling back to `mvhd`) even when the filename ends in `.mp3`. This covers AAC-LC audio in fragmented MP4/DASH containers. For actual MP1/MP2/MP3 streams, MeloReel independently counts MPEG audio frames. If a recognised MP4 container has no usable duration, MeloReel shows an unknown duration rather than trusting a potentially misleading extension-based estimate. If embedded artist/title tags are missing, a filename with the conventional `Artist - Title` pattern is used as a fallback; embedded tags always take precedence. MeloReel does not edit audio tags.

## Playback queue continuity

MeloReel remembers the active queue, its playback order, the current queue entry, shuffle preference, repeat mode and the current track's last playhead checkpoint between launches. Unavailable tracks are skipped during restoration. The queue is shown without automatically starting audio; press **Play** to resume from the saved position. Playhead checkpoints are saved every five seconds during playback and immediately on pause and application close.

## Entertainment analytics

Open **Analytics** to view monthly Music listening and Cinema viewing reports. The listening report shows qualified plays, unique tracks and artists, top tracks, artists, albums, genres and daily listening. The Cinema report shows recorded viewing time, sessions, unique movies, completed sessions, top movies, genre breakdown and daily viewing. One month selector controls both reports. Cinema viewing time uses checkpointed player progress, not wall-clock session length, and genre time is divided evenly across each movie's known genres.

A qualified music play requires 30 seconds of media progress, or 50% of a known track shorter than 30 seconds (unknown durations use the 30-second threshold). Pauses and seek jumps are not counted as listening time. Viewing and listening reports use local calendar boundaries while timestamps remain stored in UTC.

See [docs/LISTENING_ANALYTICS.md](docs/LISTENING_ANALYTICS.md) and [docs/VIEWING_ANALYTICS.md](docs/VIEWING_ANALYTICS.md) for measurement and reporting rules.

## Automatic genre classification

MeloReel continues to prefer embedded genre tags and normalises common aliases automatically. To classify tracks with no embedded genre tag, install the optional AI dependencies:

```powershell
python -m pip install -e ".[dev,genre-ai]"
```

Then open **Music**, choose **Download AI Model (~776 MB)** and wait for the one-time model download. **Classify Missing Genres** analyses local audio excerpts and stores the predictions and their provenance in SQLite. Once downloaded, the model runs offline and the music files are never uploaded or modified. Embedded tags are not overridden. The displayed model score is a relative comparison among the genre candidates, not a calibrated probability.

See [docs/GENRE_INTELLIGENCE.md](docs/GENRE_INTELLIGENCE.md) for the model, dependency, licence, confidence and offline details.

## Local data

By default, MeloReel stores its data under:

```text
%LOCALAPPDATA%\MeloReel\
    meloreel.db
    artwork\
    logs\meloreel.log
```

For development and tests, override the data directory with `MELOREEL_DATA_DIR` before starting the application.

## Application settings

Open **Settings** to choose the section MeloReel opens on launch, set the default music playback volume and manage database backups. Automatic backups are enabled by default and run no more than once every 24 hours while MeloReel is running. The page also supports manual backup, integrity verification, restore with a before-restore safety snapshot and configurable retention for automatic backups. Preferences use the existing local SQLite settings table. See [docs/SETTINGS.md](docs/SETTINGS.md) for details.

## Keyboard navigation

Use **Ctrl+1** through **Ctrl+6** to open Home, Music, Cinema, Analytics, Settings and Studio in sidebar order. Press **Ctrl+K** from anywhere in the main window to open the global Command Center, where you can search your local libraries and run application actions. Choose **Search Music** in the Command Center to focus the Music search field. Playback shortcuts are **Ctrl+Alt+Space** for play/pause, **Ctrl+Alt+Left** for previous track and **Ctrl+Alt+Right** for next track. These controls do not modify media files.

## Architecture

```text
src/meloreel/
    core/       Configuration, logging and persisted preferences
    database/   SQLite engine and SQLAlchemy models
    music/      Scanner, metadata, artwork, genre classifier/model manager, queue, playback and playlists
    analytics/  Listening session recorder and monthly reporting service
    dashboard/  Read-only collection summary and recent-activity queries
    cinema/     Movie scanner, NFO metadata, local posters, video playback, subtitles, watch history and viewing analytics
    ui/         PySide6 windows, home/music/cinema/settings pages, analytics dashboard and persistent audio playback bar
    main.py     Application entry point
```

Scanning is performed outside the Qt UI thread using Qt's worker/thread-pool facilities. The worker opens its own SQLAlchemy session through the shared engine; UI widgets are only updated through Qt signals.

## Development principles

1. Original media files are never moved, renamed, edited or deleted by the scanner.
2. The database stores media paths and metadata; it does not duplicate audio content.
3. Long-running scans and metadata extraction must not block the UI thread.
4. Embedded genre tags are normalised automatically. Optional local CLAP classification is available for tracks without embedded genre tags.
5. A track may have multiple genres.
6. Unchanged files are skipped; damaged files are reported individually.
7. Playback ordering, shuffle and repeat logic are kept independent from Qt Multimedia so they can be tested without an audio device.
8. Listening analytics count plausible media-playhead progress, not Play button presses or paused wall-clock time. Seek discontinuities are ignored and sessions are checkpointed to SQLite.
9. Playback uses Qt Multimedia's `QMediaPlayer` and `QAudioOutput`. Actual codec availability depends on the Qt media backend and its deployed runtime libraries; test the formats in your own collection before distributing a packaged build.
10. Database schema changes are versioned with Alembic. Existing pre-Alembic databases are backed up and validated before the current schema baseline is adopted.
11. Embedded genre tags are authoritative. ML predictions are stored separately with source, model ID, relative score and classification time; the first AI release only targets tracks without embedded genre tags.
12. Genre AI is optional. Its model is downloaded once and then loaded locally; no audio is uploaded for classification.
13. Cinema scanning only reads local video and sidecar metadata; it never changes original media files. Remote movie metadata is not fetched in this release.
14. Watch-time accounting uses player-position progress, ignores seeks and pauses, and checkpoints resume state locally.
15. Application preferences are stored as validated key/value entries; unsupported or invalid values fall back to safe defaults.

## Database migrations and backups

MeloReel applies versioned Alembic migrations during startup. Existing databases from earlier releases are backed up before the legacy schema is checked and adopted. Backups are written to a `backups` directory beside the active database. A database with unrecognised schema differences is not stamped as current.

The first migration records the database tables implemented in version 0.6.0. This is a compatibility baseline, not a declaration that the Cinema architecture is complete. Future Cinema design changes must be introduced as focused migrations after the architecture is agreed.

See [docs/migrations README](src/meloreel/database/migrations/README.md) for developer commands, legacy adoption behaviour and rollback precautions.


Cinema library browsing also supports genre and release-year filters, recently added and recently watched ordering, most-watched and highest-rated views, and library-wide viewing statistics. All of these features use local records only.
