# Cinema Engine (0.6.0)

The Cinema section is an offline-first catalogue and player for local movie files. It does not contact a metadata provider and does not move, rename, rewrite or delete movie files.

## Add and scan a movie folder

1. Open **Cinema**.
2. Choose **Add Movie Folder** and select a directory.
3. MeloReel scans supported video extensions in the directory tree in a background worker.
4. Select a registered folder and choose **Scan Selected** to recheck it later.

The initial file extensions are MP4, M4V, MKV, AVI, MOV, WMV, WEBM, MPG/MPEG, TS/M2TS/MTS, 3GP, OGV, VOB and FLV. Actual playback depends on the local Qt Multimedia FFmpeg backend and the codecs present in each file.

## Metadata and posters

MeloReel reads metadata from a same-name `.nfo` file or a folder-level `movie.nfo` file using the common Kodi-style XML fields: title, year, runtime, plot/outline, genre, thumb and uniqueid. Runtime values in NFO are interpreted as minutes. If NFO information is absent, the title and year are inferred conservatively from common release filenames, for example `The.Matrix.1999.1080p.BluRay.mkv`.

Movie posters are read only from local sidecars. Supported names include `<movie filename>-poster.jpg`, `<movie filename>.jpg`, `<movie filename>.png`, `poster.jpg`, `poster.png`, `folder.jpg` and `cover.jpg`. A local path in the NFO `<thumb>` field is also accepted. Remote image URLs are intentionally ignored. Validated poster images are copied into MeloReel's content-addressed artwork cache; the source image is never edited.

MeloReel does not currently perform online TMDB/IMDb matching. This keeps the scanner private and fully usable offline. Online metadata enrichment can be added later as an explicit opt-in feature.

## Movie library audit

Choose **Audit Library** in Cinema to run a read-only health check across indexed movies. The audit checks file availability and indexed file sizes, required local metadata (title, year, runtime, description and genres), and poster references. It runs in a background worker, displays findings in a review table and can export them to CSV.

The audit does not scan or re-index folders, change database records, repair metadata, fetch remote information, open movie content, or hash large video files. A missing or changed file is reported for review; the user remains in control of any later library scan or repair. Original movies, NFO files and poster sidecars are never modified.

## Playback, audio tracks and subtitles

The video player uses Qt Multimedia `QMediaPlayer` with `QVideoWidget` for video output. It supports play/pause, stop, seeking, volume, fullscreen, playback speed presets from 0.5× to 2× and resume from the last saved position. Each newly loaded movie starts at normal speed (1×). The player-reported duration is saved to the local movie record after the file loads, so files without NFO runtime data are populated after first playback.

Use the **Speed** selector to choose a slower or faster playback rate. Qt Multimedia exposes playback rate as a multiplier of normal speed, but whether a non-normal rate is honored, and the resulting audio/video quality, depends on the active media backend and file format.

When the active backend supports it, enable **Preserve pitch** to keep voices closer to their original pitch while playback speed changes. The control is disabled when compensation is unavailable and shown as locked when the backend always enables it. Pitch compensation can increase CPU usage; MeloReel does not force it on when the backend reports it unavailable.

Use the **Audio** selector to switch between embedded audio tracks, such as alternate languages or commentary. Track labels include language, codec and bitrate when the media backend exposes those values; otherwise MeloReel uses a simple track number. The selector is disabled when no audio tracks are reported. Audio track selection is session-only and does not modify the movie or its metadata.

Embedded subtitle tracks can be selected through Qt Multimedia's subtitle-track API. External `.srt` files can be selected with **Load SRT…**; matching same-name `.srt` and language-suffixed sidecars are also listed automatically. External SRT cues are rendered as a timed overlay. Use **Sync** to delay or advance external subtitles by up to 10 seconds in 250 ms steps; positive values delay subtitles and negative values advance them. **Reset** returns the selected external file to zero offset. Use **Appearance** to choose the external subtitle text and background colours, place subtitles at the bottom, middle or top of the video, set text size from 14 to 36 px and background opacity from 0% to 100%, and adjust text outline thickness and colour plus shadow strength; **Reset style** restores the defaults. Background colour and opacity are independent controls. Synchronization remains session-only and resets when a different external subtitle file is loaded. Appearance preferences are saved automatically in the local SQLite settings table and restored for later player sessions and movies. **Reset style** clears the saved appearance and returns to the built-in defaults. These preferences apply only to external SRT overlays; embedded subtitle tracks remain controlled by the media backend. Subtitle files are limited to 10 MB and unsupported markup is escaped.

Qt 6.12 added selection of audio, video and subtitle tracks to Qt Multimedia. The exact formats/codecs and embedded-track availability depend on the deployed media backend and the content itself.

## Continue Watching, watch history and resume

The **Continue Watching** filter shows available movies that are not marked watched and have a saved playhead position greater than zero. The Progress column displays elapsed and total runtime with a percentage when a runtime is known. For files without a known runtime, it shows the saved resume position without inventing a percentage.

Selecting an unfinished movie displays its resume position and estimated remaining runtime when available. The primary action changes to **Resume movie** and opens the player at the saved position. Movies without saved progress use **Play movie**; watched movies use **Play again** and start at the beginning.

MeloReel creates a watch session when playback starts and checkpoints the playhead and plausible forward media progress. Pauses and seeks do not add watch time. Playback position and watch time are persisted periodically, so closing the player or an unexpected application shutdown retains the last saved resume point. Interrupted sessions are closed during Cinema startup.

A movie is automatically marked watched when playback reaches the end. The library also allows manual watched/unwatched state, a watchlist flag and a personal rating from 0 to 10. Scanning updated metadata preserves these personal fields.

## Local database

The Cinema module adds:

- `movies`: one indexed row per local video file, metadata, personal rating, watchlist state and resume position.
- `movie_watch_sessions`: viewing session timestamps, watched seconds, last position and completion state.

The tables are created automatically in the existing SQLite database. Existing music, playlists and listening analytics are retained.


## Library discovery and viewing statistics

Cinema offers independent genre and release-year facets alongside the existing watchlist and watched-state filters. Sort orders include recently added, recently watched, most watched by recorded play time, highest rated and release year.

The library summary reports available movie count, watched and watchlisted counts, recorded viewing sessions and total recorded watch time. Each movie row also shows its session count and recorded watch time. These values come from the existing `movies` and `movie_watch_sessions` records; no new database tables or external metadata services are required.


## Monthly viewing analytics

The Analytics workspace includes a monthly Cinema report alongside Music listening analytics. It shows checkpointed viewing time, sessions started during the selected local month, unique movies, completed sessions, top movies, genre attribution and daily viewing.

Viewing time is summed from `movie_watch_sessions.watched_seconds`; it is not calculated from session duration or wall-clock time. Sessions are attributed to the local date on which playback began. For movies with multiple known genres, viewing time is divided evenly among those genres. The report reads existing Cinema records and does not add a migration or contact an online service.

See [VIEWING_ANALYTICS.md](VIEWING_ANALYTICS.md) for the exact aggregation rules.


## Personalised recommendations

Choose **For you** in the Cinema detail panel to open locally generated movie suggestions. Recommendations use personal ratings and existing watch sessions to estimate genre affinity, then rank available titles with clear reasons for each match. Watchlist entries receive a small priority boost and remain available as suggestions when there is not yet enough viewing history to build a preference profile.

Movies already marked watched, with recorded viewing sessions, with a saved resume position, or currently unavailable are excluded from the suggestion list. If no preference profile exists, MeloReel suggests only unstarted watchlist entries rather than pretending to know what the user likes. Selecting a suggestion clears the current browse filters and focuses that movie in the library.

All scoring is performed against the selected local library using existing movie and movie-watch-session records. Recommendations are deterministic and require no schema migration, external API, account or network connection.


## Curated movie collections

Use the **Collection** selector to browse all movies or a named collection. **Manage collections** creates, renames, edits descriptions and deletes collections. Select a movie and choose **Add selected** to place it in another collection. In a collection view, **Remove selected** changes only membership; the movie file, watchlist state, watched state and viewing history are not affected.

Collection order is persistent. Select **Collection order**, then use **Move up** and **Move down** to arrange titles. Search and the existing metadata filters work within the selected collection. A collection keeps its membership when a source file temporarily disappears; unavailable titles are hidden from playback browsing and reappear in their saved position after the file is indexed again.

Collections are stored in the local `movie_collections` and `movie_collection_items` tables. Migration `0003_movie_collections` creates these tables without changing existing movie or watch-session records. Original media files are never moved, renamed, rewritten or deleted when collections are edited.


## Collection progress and discovery

Select a named collection to see its saved membership count, available titles, watched titles, movies in progress, titles not started, completion percentage, session count and recorded watch time. Completion is calculated from watched versus currently available titles, so temporarily unavailable files remain part of saved membership without depressing the progress percentage. Session and watch-time totals retain historical activity for collection members, including titles whose source files are currently unavailable.

Use the collection sort control to order collections by name, most recently added membership, saved size, recorded watch time or completion. The collection manager shows the same progress summary for each list. Sorting changes only the browse order; it never changes saved movie order inside a collection. Duplicate membership attempts are idempotent and cannot create repeated movie entries.

All collection summaries are calculated from the existing `movie_collections`, `movie_collection_items`, `movies` and `movie_watch_sessions` tables. No additional migration or online service is required.
