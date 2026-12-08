# Cinema viewing analytics

The **Analytics** workspace includes a monthly Cinema report alongside the existing listening report. The month selector applies to both sections.

## Monthly measures

- **Viewing time:** the sum of checkpointed `watched_seconds` values from movie watch sessions.
- **Sessions:** all movie watch sessions that started during the selected local calendar month, including sessions with no recorded progress yet.
- **Unique movies:** distinct movie records with a session started during that month.
- **Completions:** sessions whose persisted completion flag is true. This is not inferred from wall-clock time or a partial watch.

Top movies are ranked by recorded viewing time, then session count. The movie detail row shows viewing time, sessions and completions.

## Genre and daily attribution

When a movie has multiple known genres, its viewing time is divided evenly across those genres. This keeps the sum of genre values equal to the overall viewing time for genre-tagged sessions instead of counting the same minutes multiple times. Empty, missing and `Unclassified` labels are ignored.

Daily totals use the local calendar day on which each session started. Stored timestamps remain UTC. Month boundaries are converted from local midnight to UTC before querying, including month transitions across UTC dates.

## Data and privacy

The report reads the existing `movies` and `movie_watch_sessions` tables. It creates no new history records, schema migrations, remote requests or metadata lookups. Sessions are recorded by the existing Cinema player. Viewing analytics are available only for history already stored by MeloReel; earlier watch activity cannot be reconstructed.
