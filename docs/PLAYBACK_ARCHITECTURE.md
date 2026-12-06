# MeloReel Playback Architecture

## Runtime components

- `music/queue.py` owns queue order, selected start positions, shuffle and repeat behaviour. It has no Qt or database dependency, making it straightforward to test.
- `music/playback.py` owns `QMediaPlayer` and `QAudioOutput`, translates player state into application signals, handles local-file URLs, seeking, volume, end-of-media transitions and deferred resume seeking after media loading.
- `ui/music/player_bar.py` renders the persistent bottom controls and queue inspector. It communicates with the controller through signals and public actions; it does not call the database directly.
- `music/playlists.py` persists user playlists and ordered track membership in SQLite.
- `database/models/playlist.py` defines the new `playlists` and `playlist_tracks` tables.

## Playback flow

1. The music library page maps the visible table rows to their `TrackListItem` records.
2. Selecting **Play Selected** or double-clicking a track creates a queue from the current visible library order and starts at the chosen row.
3. **Add to Queue** appends selected tracks after the existing playback order. **Play Next** inserts them directly after the current item. Both actions preserve the current media source, playhead, shuffle and repeat settings.
4. When either action is used with an empty queue, the first added item becomes current. **Add to Queue** leaves it stopped; **Play Next** starts it immediately because there is no current item to finish first.
5. The controller checks that a track selected for playback exists, sets a `QUrl` local-file source and starts playback when requested.
6. Qt Multimedia reports asynchronous playback state, position, duration and errors. The persistent bar updates from those events.
7. At end-of-media, the queue manager applies the current repeat/shuffle rules and the controller loads the next item.

## Queue semantics

- **Repeat off:** reaching the end of the queue stops playback.
- **Repeat all:** reaching the end starts another pass through the queue. With shuffle enabled, the next pass is reshuffled and avoids immediately repeating the just-finished track when the queue has more than one item.
- **Repeat one:** natural end-of-track repeats the current track. Pressing Next still advances to the next queue item.
- Enabling shuffle mid-queue preserves the already-played portion and shuffles only the remaining items. Disabling shuffle restores natural library/playlist order while retaining the current track.
- Queue append preserves the existing playback order and adds entries at its end. **Play Next** inserts entries after the current item, ahead of all existing upcoming items, including when shuffle is enabled.
- Queue insertion allows repeated track entries. Each queue entry has its own position even when multiple entries reference the same library track.

## Queue persistence

The active queue is stored as track IDs plus the canonical track list order, the current playback-order permutation, the selected queue position, shuffle preference and repeat mode. The snapshot is a single namespaced value in the existing `app_settings` table; no migration is required.

On startup MeloReel restores available tracks and skips entries that have since become unavailable. If the selected queue entry is unavailable, the next available entry in the saved playback order becomes current and the resume position is reset. A playhead checkpoint is updated every five seconds during playback and immediately on pause and application close. The restored queue is displayed but audio is not started automatically. Press **Play** to resume the selected track from its last checkpoint. Queue snapshots never store file bytes or alter source media.

## Playlist persistence

Playlist names are unique case-insensitively. Each playlist stores ordered membership through `playlist_tracks.position`. Adding an already-present track is idempotent. Removing a playlist membership does not remove its library track. Deleting a playlist removes only the playlist and its membership rows.

The new tables are created by the existing idempotent SQLAlchemy `create_all` startup path. A formal Alembic migration chain will be introduced before more complex schema changes.

## Media backend

The player uses Qt Multimedia's `QMediaPlayer` and `QAudioOutput`. `setSource()` is asynchronous, so the controller listens to playback-state, media-status, position, duration and error signals. Actual decoder/codec support depends on the Qt multimedia backend and its runtime libraries. Validate every media family in the target collection on Windows before packaging a release.


## Keyboard and collection controls

Playback can be controlled from anywhere in the main window with **Ctrl+Alt+Space** to toggle play or pause, **Ctrl+Alt+Left** to play the previous track, and **Ctrl+Alt+Right** to play the next track. These combinations are separate from the existing section navigation and Music search shortcuts.

The queue inspector also supports row context actions: **Play Now**, **Play Next**, and **Remove from Queue**. Play Next moves the selected queue entry immediately after the current entry without interrupting the current track.

Album and artist collections can be appended to the queue or inserted to play next. These actions use the same disc, track, release-year and album ordering as Play Album and Play Artist. They do not replace the active queue. When the queue is empty, Add to Queue selects the first added track without starting audio; Play Next starts it.
