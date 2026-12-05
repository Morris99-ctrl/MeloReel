# Home dashboard

The Home section provides a read-only overview of the local MeloReel database.

## Collection totals

- **Available tracks:** audio records whose source files were present during the last completed scan.
- **Artists and albums:** distinct artists and albums referenced by available tracks.
- **Available movies:** movie records whose source files were present during the last completed scan.
- **Playlists:** saved local playlists.
- **Registered folders:** enabled music and movie library locations.

Unavailable source files are not counted as available media and are not shown in the recently added lists. Their catalogue records are retained by the scanners.

## Recent activity

The dashboard shows up to five recently added tracks, recently indexed movies and listening sessions with positive recorded listening time. Recent lists are ordered newest first. Listening history uses the session's saved title and artist snapshot, so prior activity remains visible even if its source file later becomes unavailable.

Timestamps are stored in UTC and displayed in the computer's local timezone. The dashboard refreshes when Home is opened and also has a manual Refresh button.

## Data and Cinema boundary

The dashboard reads the existing Music, listening analytics and current provisional v0.6.0 Cinema records. It does not modify media, database records, ratings, watchlists or playback state. It does not introduce or finalize Cinema architecture, and no schema migration is required.
