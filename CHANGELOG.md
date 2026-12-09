# Changelog

## Unreleased

- Refresh the shared Velvet Vault visual system with obsidian/plum surfaces and distinct coral Music, amber Studio, violet Cinema and cyan Analytics accents across native Qt and bundled web workspaces.
- Add a persistent application header with a real Command Center action and live Music, Cinema, Studio or Idle audio-focus status driven by playback state signals.
- Restyle the bundled navigation, Home dashboard and Music Studio using local CSS and system-font fallbacks; preserve offline operation, reduced-motion support, existing WebChannel boundaries and playback engines.
- Consolidate Music library management and optional Genre AI commands into compact menus, keep core folder and playback actions visible, and place playlist management within the Playlist tab.
- Preserve existing Music scanning, Genre AI workers, queue semantics, playlist persistence and browse-state preferences while reorganizing the workspace controls.
- Delete the main window on accepted close so its navigation, Home and Studio WebEngine views/pages are destroyed before Qt releases the shared WebEngine profile; add a shutdown regression test.


- Add safe **Relocate Folder** actions to Music and Cinema for libraries moved to another drive or directory.
- Remap indexed media paths by their relative location while retaining database IDs and all playlist, rating, collection, watch-history and analytics relationships.
- Validate destination roots, reject overlapping libraries and path collisions, and mark unmatched media unavailable without moving or modifying source files.
- Reject relocations when no indexed media files match the selected destination, leaving the existing library registration untouched.
- Flag file-size changes for the next normal scan; clear the location's last-scan marker after relocation.
- Document the folder-relocation workflow and correct the Studio navigation shortcut guidance.


- Add a local HTML Music Studio workspace with four Web Audio synth patches, three-band EQ, dynamics control, stereo RMS meters and local-file audition.
- Keep Studio DSP separate from the Qt Multimedia library player; coordinate Music, Studio and Cinema audio focus, and release temporary local-file object URLs on replacement and shutdown.
- Bundle Studio HTML, CSS and JavaScript assets and verify them during Windows packaging; no new Python dependencies or database migration are required.
- Redesign the Home dashboard with a locally hosted HTML/CSS experience, five collection metrics, Continue Watching cards and media activity lists.
- Feed dashboard presentation data from the existing read-only HomeDashboardService and route Home navigation, resume and replay actions through a restricted Qt WebChannel bridge.
- Preserve current catalogue availability checks, Music queue playback, Cinema resume behaviour, local timestamps and offline-only operation.
- Introduce a locally bundled HTML/CSS/JavaScript navigation shell hosted by Qt WebEngine.
- Connect shell navigation, sidebar density and the existing Command Center through a restricted Qt WebChannel bridge with page-name validation.
- Keep all web assets local and block web-shell access to remote resources; retain native workspace pages and existing Python services during incremental UI migration.
- Extend Windows packaging to include and verify the Qt WebEngine helper process, browser resources and local shell assets.
- Persist external SRT subtitle appearance preferences across player sessions and movies using the existing local SQLite settings table.
- Automatically restore text size, placement, text and background colours, background opacity, outline and shadow; **Reset style** clears the saved choices.
- Validate stored appearance values and safely fall back to defaults when settings are missing or malformed, without a schema migration.
- Add adjustable external SRT subtitle text outlines with a configurable colour and 0 to 4 px thickness.
- Add a separate text-only subtitle shadow strength control, and include both effects in Reset style.
- Retain outline and shadow settings across external subtitle file changes during the player session; keep them disabled for embedded tracks.
- Add a session-only background colour picker for external SRT subtitle overlays.
- Combine the selected background colour with the existing opacity slider and include both in Reset style.
- Retain the background colour across external subtitle file changes without modifying subtitle or movie files.
- Add a session-only text colour picker for external SRT subtitle overlays.
- Include text colour in Reset style and retain it across external subtitle file changes during the player session.
- Keep the text colour control disabled when external subtitles are inactive or an embedded track is selected.
- Add bottom, middle and top placement options for external SRT subtitle overlays.
- Include subtitle position in the existing session-only appearance reset and retain the selected position across external subtitle file changes.
- Keep subtitle positioning unavailable for embedded tracks and when external subtitles are off.
- Add adjustable external SRT subtitle text size from 14 to 36 px and background opacity from 0% to 100%.
- Add a one-click subtitle appearance reset and retain appearance choices across external subtitle file changes during the player session.
- Keep subtitle appearance controls inactive unless an external SRT overlay is active, without changing embedded tracks, media files or database records.
- Add external SRT subtitle synchronization controls with 250 ms steps, a ±10 second range and one-click reset.
- Apply delay and advance offsets to external subtitle cue timing only, without changing subtitle files, embedded tracks or playback state.
- Keep subtitle synchronization session-only and reset its offset when a different external subtitle file is loaded.
- Add a Cinema **Preserve pitch** control for playback-speed changes when supported by the active Qt Multimedia backend.
- Reflect configurable, always-on and unavailable pitch-compensation backend states without pretending unsupported controls are active.
- Explain CPU overhead and retain Qt's backend-dependent default pitch-compensation behavior.
- Add Cinema playback speed presets from 0.5× to 2×, with normal speed restored for each newly loaded movie.
- Validate playback rates and expose Qt Multimedia rate changes through the Cinema playback controller.
- Document that actual non-normal playback support and quality depend on the active media backend and file format.
- Add embedded Cinema audio track selection for alternate languages and commentary tracks.
- Show available audio track language, codec and bitrate metadata when supplied by the media backend, with safe fallback labels when metadata is absent.
- Keep audio track selection session-only and leave movie files, database records and network behaviour unchanged.
- Add a read-only Cinema library audit for unavailable entries, missing or changed video files, incomplete local metadata and broken poster references.
- Run Cinema audits in a background worker, show progress and export review findings to CSV without hashing video content or changing media/database records.
- Add a reproducible Windows 64-bit PyInstaller build with Qt Multimedia FFmpeg runtime checks and Windows executable version metadata.
- Produce a portable ZIP with a launcher that stores its database, artwork, logs and backups beside the extracted application.
- Produce a per-user NSIS installer with same-path upgrades and an uninstall routine that preserves `%LOCALAPPDATA%\MeloReel` user data.
- Add a packaged-app self-check and CI coverage for fresh SQLite migration loading, installer upgrade, uninstall and user-data preservation.
- Document Windows installation, portable operation, data locations, backup precautions, unsigned-build warnings and optional genre-AI packaging boundaries.
- Add verified manual and automatic SQLite backups with a daily schedule and configurable automatic-backup retention.
- Add backup verification for SQLite integrity, foreign keys and required MeloReel schema tables.
- Add staged database restore with a verified before-restore safety snapshot, migration handling and rollback recovery.
- Add Settings controls for backup creation, verification, restore, automatic backups and retention without a database migration.
- Keep manual and before-restore safety snapshots outside automatic retention, and leave original media files untouched.
- Add **Play selected** and **Open in Cinema** actions to Home recently added music and movies.
- Retain stable catalogue IDs for recent additions and route actions through the existing Music queue and Cinema selection flow.
- Recheck media availability when a Home action runs, without adding a migration or changing original media.
- Add a **Play again** action to Home recent listening activity, including double-click playback for an available selected track.
- Keep unavailable or deleted source tracks visible in historical listening snapshots while disabling replay for those entries.
- Route replay through the existing Music library service and shared playback queue without adding a migration or changing prior listening sessions.

- Add a Home **Continue Watching** panel for available unfinished movies with saved progress.
- Show resume position, watched percentage and remaining runtime when the movie duration is known.
- Resume the selected movie through the existing Cinema player and watch tracker without adding a migration or duplicate playback state.

- Add monthly Cinema viewing analytics alongside the existing listening dashboard.
- Report checkpointed viewing time, watch sessions, unique movies, completed sessions, most-watched movies, genre attribution and daily viewing.
- Calculate local-calendar month boundaries and divide a movie's viewing time evenly across its known genres.
- Reuse existing movie watch-session records without adding a database migration or network dependency.
- Correct the README keyboard guidance for Ctrl+K and document the global Command Center.

- Add a collapsible 68px icon navigation rail with an expanded 220px mode while preserving section shortcuts and navigation destinations.
- Replace Ctrl+K direct search with a global offline Command Center for local tracks, artists, albums, movies, playlists, smart playlists, collections and application actions.
- Add Command Center actions for workspace navigation, local library scans and folders, Music search, and resuming existing music or movie playback.
- Add transient shell toasts for playback queue restoration and Music and Cinema scan feedback.
- Preserve existing music and movie search behaviour, playback and scan workers without adding a database migration.

- Introduce the Velvet Vault design tokens and a central application stylesheet with distinct Music mint and Cinema amber accents.
- Add a bundled, tintable SVG icon helper for consistent offline-first navigation and playback iconography.
- Apply shared styling across the app shell, Music, Cinema, Home, Analytics, Settings and player surfaces without changing media or database behaviour.

- Show collection-level available, watched, in-progress and not-started counts, completion percentage, session totals and recorded watch time.
- Sort collections by name, most recently added membership, size, recorded watch time or completion progress.
- Make the collection manager show progress summaries and explain unavailable memberships.
- Treat unique-constraint membership collisions as safe duplicate additions without changing collection order.
- Add collection intelligence using existing movie, membership and watch-session records without another migration.

- Add persistent Cinema collections with custom names and descriptions.
- Add and remove movie memberships independently of watchlist and watched state.
- Persist collection order with move-up and move-down controls, and support search within a selected collection.
- Add a versioned SQLite migration for movie collections while preserving existing movie and watch-history records.

- Add local Cinema recommendations ranked from personal ratings, genres and watch-session history.
- Explain recommendation matches and offer direct navigation to suggested movies.
- Exclude watched, partially watched and unavailable movies while retaining watchlist suggestions when no preference profile exists.
- Keep recommendations deterministic, offline-first and migration-free.

- Add Cinema discovery sorting for recently added, recently watched, most watched, highest rated and release year.
- Add independent genre and release-year filters that combine with watchlist and watched-state filters.
- Show per-movie watch-session counts and total recorded watch time, plus library-wide viewing statistics.
- Derive Cinema intelligence from existing records without a schema migration or media-file changes.

- Add a **Continue Watching** Cinema filter for available, unfinished movies with saved progress.
- Show movie progress as elapsed time and percentage, plus the saved resume point and remaining runtime when known.
- Make the selected movie action explicit: Resume movie, Play movie or Play again.
- Document the playback hotkeys added in Phase 11 alongside the existing navigation shortcuts.

- Add **Add to Queue** and **Play Next** for selected music tracks without interrupting the current item.
- Preserve the current playback checkpoint, shuffle order and repeat settings when new tracks are appended or inserted next.
- Checkpoint the current music playhead and resume from that position after an explicit Play action, without autoplaying on launch.
- Save playhead checkpoints every five seconds during playback and immediately on pause and application close, with safe fallback for older queue snapshots.

- Persist the active playback queue, queue order, selected entry, shuffle preference and repeat mode between launches.
- Restore only currently available queue tracks without auto-starting audio or changing source media.
- Safely skip tracks that became unavailable and select the next available queue entry.

- Add interactive playback queue controls to reorder, remove and clear queued tracks without interrupting the current item.
- Preserve the current track when moving other queue items, and advance to the next queued track when the current item is removed.
- Start playback from a selected queue row while preserving the visible queue order.
- Remember the selected music folder, search text, genre filter and browse tab across launches without adding database tables.
- Add a one-click Music reset action for search, genre and artist or album browse filters.
- Add Ctrl+1 through Ctrl+5 section navigation and Ctrl+K direct Music search focus.
- Precompute per-track search and genre indexes, cache local artwork icons and batch table redraws for smoother repeat browsing.
- Add a read-only music library audit for exact duplicate audio content, incomplete metadata, missing artwork, changed or missing files and unavailable entries, with CSV reports.
- Add advanced smart playlist sorting, optional result limits, random ordering and minimum rule matching while preserving older saved definitions.
- Add listening library discovery views for recently played, most and least played, never played and most listened tracks, with date windows and direct queue playback.
- Extend smart playlist rules with qualified play counts, total listened time and last played age conditions using existing listening sessions.
- Add a versioned Alembic baseline for the current 0.6.0 database schema.
- Back up file-backed SQLite databases before adopting the pre-Alembic schema.
- Validate legacy tables and columns before stamping the baseline.
- Add regression tests for fresh databases, legacy data preservation, schema drift and backups.
- Add a Windows Python 3.14 GitHub Actions test workflow.
- Record that the current Cinema schema is provisional and future architecture changes require separate migrations.
- Add persisted startup-section and default music-volume preferences.
- Replace the Settings placeholder with controls for application preferences and local database information.
- Add preference validation, safe fallback defaults and targeted reset behaviour.
- Replace the Home placeholder with live collection counts, recently added media and recent listening activity.
- Add read-only dashboard queries, manual and navigation refresh, empty states and quick navigation actions.
- Add unit and UI coverage for dashboard counts, ordering, availability filters and refresh behaviour.
- Add dedicated Tracks, Albums and Artists browsing with album-artist aware grouping and exact collection drill-down.
- Add music collection summary counts, contextual browse hints and clear empty states for zero-result views.
- Improve album artwork sizing, browse-table proportions, row spacing and selection feedback.
- Add direct album playback and one-click album-to-playlist actions in disc and track order.
- Preserve album sequence when shuffle is enabled for other queues without changing the global shuffle preference.
- Add full artist playback and artist-to-playlist actions, ordered by release year, album, disc and track.
- Add a dedicated playlist browser with persistent track reordering, direct playback and playlist-only removal.
- Add playlist renaming with whitespace normalization and case-insensitive duplicate protection.
- Add local M3U/M3U8 playlist import and export with UTF-8 metadata, relative path handling and explicit missing, unavailable, duplicate and non-local entry reporting.
- Add versioned, checksum-verified playlist backups and non-destructive restore with path matching, collision handling and unavailable-track retention.
- Add editable playlist descriptions with normalized line breaks, length validation, playlist browser display and selection tooltips.
- Add saved smart playlists with AND/OR metadata rules for title, artist, album, genre, duration, year, codec, bitrate and lossless status.
- Integrate smart playlists into the Music Library selector and playlist browser with live match counts, read-only results, automatic refresh and full-result playback.
- Evaluate smart playlist matches directly against current library metadata, with capped previews and full-match playback.
- Add a focused Alembic migration and regression coverage while keeping smart playlist definitions separate from manual playlist memberships.


## 0.6.0 - Cinema engine

- Add movie-folder registration and background scanning for common local video extensions.
- Extract title/year from release filenames and local Kodi-style NFO sidecars.
- Discover and cache local poster artwork without downloading remote images.
- Add movie search, watchlist/watched filters, personal ratings and detail view.
- Add Qt Multimedia video playback using QVideoWidget, including resume position, seeking, volume and fullscreen.
- Add embedded subtitle-track selection and external SRT subtitle overlay.
- Persist watch sessions, watched-time checkpoints, completion state and resume positions.
- Recover interrupted movie sessions at Cinema startup.
- Preserve personal movie state when rescanning changed metadata.
- Keep online metadata enrichment out of the offline-first core.

## 0.5.1 - Genre intelligence hardening

- Handle non-zero audio-stream start timestamps when extracting CLAP excerpts.
- Retry tracks previously marked unavailable once they reappear in the library.
- Add model-file validation and excerpt-window regression tests.
- Make CLAP embedding extraction tolerant of Transformers output wrapper variations.

## 0.5.0 - Offline genre intelligence

- Add optional local zero-shot genre classification with LAION `larger_clap_music` CLAP.
- Add a pinned, one-time model download flow; inference loads local files only.
- Add PyAV audio excerpt decoding with content-based container detection.
- Analyse up to three excerpts per track to reduce dependence on intros/outros.
- Add a genre classification service that processes untagged tracks in independent transactions.
- Preserve embedded genre assignments as the authoritative source.
- Persist ML source, relative score, model ID, timestamp and per-track classification status.
- Add UI controls to install the optional model and classify missing genres in the background.
- Add existing-database upgrades for genre classification provenance and status columns.
- Explain that CLAP scores are relative comparisons rather than calibrated probabilities.
- Keep AI dependencies optional so the regular MeloReel installation stays lightweight.

## 0.4.0 - Listening analytics

- Add playback-aware listening sessions and monthly analytics.
- Record actual playhead progress rather than Play button clicks.
- Ignore pauses and seek jumps, and checkpoint in-progress sessions.
- Add monthly listening time, qualified plays, top tracks/artists/albums/genres and daily activity.

## 0.3.2 - Playback signal test correction

- Correct PySide6 signal meta-object assertions to pass strings rather than bytes.

## 0.3.1 - Playback signal compatibility

- Use 64-bit Qt signal types for media position and duration events.

## 0.3.0 - Music playback engine

- Add Qt Multimedia audio playback, persistent player controls and queue ordering.
- Add shuffle, repeat modes and persistent local playlists.

## 0.2.2 - MP4/AAC duration detection

- Detect ISO-BMFF containers by signature, not extension.
- Read MP4 audio-track duration and identify AAC files with misleading `.mp3` suffixes.

## 0.2.0 - Music library

- Add folder scanning, metadata extraction, artist/album cataloguing and artwork caching.
- Add genre tag normalisation and incremental rescanning.

## 0.1.0 - Project foundation

- Add PySide6 application shell, SQLite persistence, configuration, logging and tests.
