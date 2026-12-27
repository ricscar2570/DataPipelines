PRAGMA foreign_keys=ON;
PRAGMA journal_mode=WAL;
PRAGMA synchronous=FULL;
CREATE TABLE IF NOT EXISTS batches(
 seq INTEGER PRIMARY KEY, label TEXT UNIQUE NOT NULL, digest TEXT NOT NULL,
 input_rows INTEGER NOT NULL, accepted INTEGER NOT NULL, duplicates INTEGER NOT NULL,
 rejected INTEGER NOT NULL, committed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK(input_rows=accepted+duplicates+rejected)
);
CREATE TABLE IF NOT EXISTS dim_artist(artist INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dim_song(song INTEGER PRIMARY KEY, artist INTEGER NOT NULL REFERENCES dim_artist,
 title TEXT NOT NULL, duration_ms INTEGER NOT NULL CHECK(duration_ms BETWEEN 1 AND 86400000));
CREATE TABLE IF NOT EXISTS dim_date(day TEXT PRIMARY KEY, month TEXT NOT NULL, weekday INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dim_listener(
 listener INTEGER NOT NULL, valid_from INTEGER NOT NULL, valid_to INTEGER,
 plan TEXT NOT NULL CHECK(plan IN ('free','paid')),
 PRIMARY KEY(listener,valid_from), CHECK(valid_to IS NULL OR valid_from<valid_to)
) WITHOUT ROWID;
CREATE UNIQUE INDEX IF NOT EXISTS one_current ON dim_listener(listener) WHERE valid_to IS NULL;
CREATE TABLE IF NOT EXISTS fact_play(
 event_id INTEGER PRIMARY KEY, ts_ms INTEGER NOT NULL, day TEXT NOT NULL REFERENCES dim_date,
 listener INTEGER NOT NULL, valid_from INTEGER NOT NULL, song INTEGER NOT NULL REFERENCES dim_song,
 session_id INTEGER NOT NULL, observed_plan TEXT NOT NULL, batch_seq INTEGER NOT NULL REFERENCES batches,
 source_line INTEGER NOT NULL,
 FOREIGN KEY(listener,valid_from) REFERENCES dim_listener(listener,valid_from) DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX IF NOT EXISTS by_listener ON fact_play(listener,ts_ms,event_id);
CREATE INDEX IF NOT EXISTS by_batch ON fact_play(batch_seq);
CREATE INDEX IF NOT EXISTS by_day ON fact_play(day,song);
CREATE TABLE IF NOT EXISTS quarantine(
 batch_seq INTEGER REFERENCES batches, line INTEGER, reason TEXT NOT NULL,
 PRIMARY KEY(batch_seq,line)
) WITHOUT ROWID;
CREATE VIEW IF NOT EXISTS plays AS
 SELECT f.event_id,f.day,f.ts_ms,f.listener,d.plan,f.song,s.artist,s.duration_ms,
        f.session_id,f.batch_seq,f.source_line
 FROM fact_play f JOIN dim_listener d USING(listener,valid_from) JOIN dim_song s USING(song);
CREATE VIEW IF NOT EXISTS daily_activity AS
 SELECT day,plan,count(*) AS plays,count(DISTINCT listener) AS listeners,
        sum(duration_ms) AS listening_ms,max(batch_seq) AS last_batch
 FROM plays GROUP BY day,plan;
CREATE VIEW IF NOT EXISTS dim_time AS
 SELECT ts_ms, datetime(ts_ms/1000,'unixepoch') AS utc_second,
        CAST(strftime('%H',ts_ms/1000,'unixepoch') AS INTEGER) AS hour,
        CAST(strftime('%d',ts_ms/1000,'unixepoch') AS INTEGER) AS day_of_month,
        CAST(strftime('%W',ts_ms/1000,'unixepoch') AS INTEGER) AS week_monday,
        CAST(strftime('%m',ts_ms/1000,'unixepoch') AS INTEGER) AS month,
        CAST(strftime('%Y',ts_ms/1000,'unixepoch') AS INTEGER) AS year,
        CAST(strftime('%w',ts_ms/1000,'unixepoch') AS INTEGER) AS weekday
 FROM (SELECT DISTINCT ts_ms FROM fact_play);
