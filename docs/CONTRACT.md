# Contracts and measures

## Inputs

Supply two immutable UTF-8 JSON Lines files. The song file must contain the complete set of songs needed for the event file. See [tracks](../examples/songs.jsonl) and [listening events](../examples/events.jsonl).

| Input | Fields and rules |
| --- | --- |
| Catalog | song_id and artist_id are stable strings. artist_name and title are trimmed. duration is seconds, rounded half up to integer milliseconds. |
| Playback | page must be NextSong. Other named pages are counted separately. userId is positive. sessionId and itemInSession may be zero. ts is UTC epoch milliseconds from 2000 through 2099. level is free or paid. |
| Matching | Require one distinct song for the trimmed title, trimmed artist name and duration rounded to milliseconds. Reject missing or ambiguous matches to prevent a many-to-many join. |
| Identity | Source listener, session, item ordinal and timestamp determine the playback key. Namespaced SHA-256 values are reduced to 63-bit integers. Conflicting payloads under one playback ID fail the transaction. Preserve original inputs to investigate collisions. |

The file adapter produces the same six canonical fields as the demo generator. The batch digest covers length-prefixed normalized candidate records in source order. Ignored navigation and discarded attributes do not affect it. Invalid adapted entries become redacted placeholders. Keep a separate source file checksum if byte-level provenance is needed. A source line in the warehouse is the candidate ordinal after skipping navigation. Catalog loading is an independent idempotent transaction, so new valid catalog entries can remain after a failed fact batch. No names or raw payloads are copied to quarantine.

## Grain and lineage

- **batches** stores one committed label, digest, monotonic sequence, time and counts. Input rows equal accepted plus duplicates plus rejected. A replay returns the original receipt with replayed=true.
- **fact_play** stores one immutable event and points to a source batch and candidate ordinal. Keys in dim_song, dim_artist and dim_date must resolve. The listener version key can change during a late backfill.
- **dim_listener** stores observed subscription changes as half-open time ranges. At the exact transition the new plan applies. Two incompatible plans for one listener at the same instant are rejected. Missing periods before the first observation are unknown. This is inferred playback history, not contractual subscription history.
- **dim_time** exposes distinct UTC millisecond timestamps and calendar fields. Monday week numbers follow SQLite %W. The date grain is UTC.
- **quarantine** stores ordinal and reason only. The default reject budget is zero. Increasing it allows a partial batch and should be recorded with the source run.

## Business questions

| Question | Model | Interpretation |
| --- | --- | --- |
| How does activity differ by subscription tier? | daily_activity | Count events and distinct listeners by UTC date and observed plan. A listener changing tier can occur in both rows. |
| Which artists lead on each day? | artist_rank | Rank by number of plays and break ties with the artist key. |
| Which cohorts return? | retention | The first observed activity month defines the cohort. Divide active users by original cohort size. Missing months have no row and are not forecasts. |

Listening milliseconds are the sum of catalog durations, a nominal measure of music selected. Skip behavior and actual time spent are unavailable. The Parquet export includes only the three aggregate models. Small cohorts still require disclosure review before external distribution.
