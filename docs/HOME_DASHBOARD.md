# Home dashboard

The Home section is rendered with the local HTML/CSS interface and provides a visual overview of the MeloReel database plus quick actions for recently added media, recent listening and unfinished Cinema viewing. The decorative artwork is drawn locally with CSS; no movie posters, remote images or media files are fabricated or downloaded for the dashboard.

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

The dashboard shows up to five recently added tracks, recently indexed movies and listening sessions with positive recorded listening time. Recent lists are ordered newest first and include only media currently marked available. Listening history uses the session's saved title and artist snapshot, so prior activity remains visible even if its source file later becomes unavailable.

Select a recently added track and choose **Play selected** to start it through the shared Music playback queue. Select a recently added movie and choose **Open in Cinema** to navigate to its library folder and show its details without automatically starting playback. Both actions use the current catalogue ID rather than a saved path. The receiving Music or Cinema flow checks availability again, so a file that disappears after Home refresh is not played or opened as if it were still present.

Select a recent listening row and choose **Play again**, or double-click the row, to start that available library track through the existing Music playback queue. Historical sessions whose source track is missing or unavailable remain visible but cannot be replayed. Playback uses the current indexed track and starts from the beginning; it does not rewrite or resume an old listening session.

Timestamps are stored in UTC and displayed in the computer's local timezone. The dashboard refreshes when Home is opened and also has a manual Refresh button. The five collection totals are shown as metric cards, unfinished movies use progress cards, and recent additions and listening activity use compact media rows. Presentation values are sent from Python to the local Home page through Qt WebChannel. Database titles and descriptive fields are inserted as text, not interpreted as HTML.

## Data and playback boundary

The dashboard reads existing Music, listening analytics, movie and saved watch-position records. It does not modify media, ratings or historical listening sessions. Playback and navigation change only after the user explicitly chooses Resume, Play again or a recent media action. Movie resume and selection delegate to Cinema's existing player and library flow. Music replay delegates to the shared Music playback queue; the existing listening tracker records a new session rather than rewriting an earlier session. No schema migration, duplicate session recorder or network dependency is introduced.
