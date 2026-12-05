# Listening Analytics Design

## What MeloReel measures

Analytics begin accumulating after version 0.4.0 is installed. Earlier listening activity cannot be reconstructed because the previous releases did not store playback sessions.


MeloReel records media-playhead progress while `QMediaPlayer` is in its playing
state. It does not count time spent paused, time spent stopped, or large
forward/backward jumps caused by seeking. A session is checkpointed to SQLite
every five accumulated listening seconds and when paused, changed or stopped.
An unexpected shutdown can therefore lose at most the uncheckpointed tail of
the current session (normally less than five seconds).

A qualified play is recorded after 30 seconds of media progress. For a track
shorter than 30 seconds, the threshold is 50% of its known duration. Unknown
track durations use the 30-second threshold. Pressing Play alone does not count
as a play.

## Persistence

`listening_sessions` stores a snapshot of the track title, artist, album, genre
labels, path, duration, UTC start/end timestamps, accumulated listening seconds,
last playhead position, qualified-play flag and natural-completion flag. Track
metadata is snapshotted so later tag corrections do not rewrite historical
reports. The optional track foreign key uses `ON DELETE SET NULL`.

On application startup, unfinished rows are closed as interrupted sessions.
The listening-time checkpoint already stored in SQLite is retained.

## Monthly report semantics

Reports use the computer's local timezone by default. Timestamps are stored in
UTC and converted to local time for month and day boundaries. A listening
session is attributed to the local calendar day and month on which it began.
Genre listening time is divided evenly among a track's assigned genres, so
multi-genre tracks do not inflate the sum of genre time compared with total
listening time.

Top tracks are ranked by qualified plays, then listening time. Top artists,
albums and genres are ranked by listening time, then qualified plays.

## Boundaries

The current release measures media timeline progress. It cannot prove that a
human was physically listening (for example, a muted player still advances).
It is a local personal analytics feature, not a streaming-service telemetry
system. Cross-device synchronization and movie-viewing analytics are later
work.
