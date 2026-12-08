# Home dashboard

The Home section provides a read-only overview of the local MeloReel database and a direct way to resume unfinished Cinema viewing.

## Continue Watching

The dashboard lists available movies that are not marked watched and have a positive saved player position. Each entry shows the title, the saved position, a percentage when the movie runtime is known, remaining time when it can be calculated, and the last completed or paused viewing time.

Choose a row and select **Resume selected**, or double-click the row, to open that movie through Cinema's existing player flow. Playback starts from the movie's saved position. If the source file is no longer available or the movie was marked watched after the dashboard was loaded, the existing Cinema availability and playback checks remain authoritative.

Movies without a known runtime still appear when they have a saved position. MeloReel shows the resume position and labels the remaining time as unknown rather than guessing.

## Collection totals

- **Available tracks:** audio records whose source files were present during the last completed scan.
- **Artists and albums:** distinct artists and albums referenced by available tracks.
- **Available movies:** movie records whose source files were present during the last completed scan.
- **Playlists:** saved local playlists.
- **Registered folders:** enabled music and movie library locations.

Unavailable source files are not counted as available media and are not shown in the recently added or Continue Watching lists. Their catalogue records are retained by the scanners.

## Recent activity

The dashboard shows up to five recently added tracks, recently indexed movies and listening sessions with positive recorded listening time. Recent lists are ordered newest first. Listening history uses the session's saved title and artist snapshot, so prior activity remains visible even if its source file later becomes unavailable.

Select a recent listening row and choose **Play again**, or double-click the row, to start that available library track through the existing Music playback queue. Historical sessions whose source track is missing or unavailable remain visible but cannot be replayed. Playback uses the current indexed track and starts from the beginning; it does not rewrite or resume an old listening session.

Timestamps are stored in UTC and displayed in the computer's local timezone. The dashboard refreshes when Home is opened and also has a manual Refresh button.

## Data and playback boundary

The dashboard reads existing Music, listening analytics, movie and saved watch-position records. It does not modify media, ratings or historical listening sessions. Playback changes only after the user explicitly chooses Resume or Play again. Movie resume delegates to Cinema's existing player and watch tracker. Music replay delegates to the shared Music playback queue; the existing listening tracker records a new session rather than rewriting an earlier session. No schema migration, duplicate session recorder or network dependency is introduced.
