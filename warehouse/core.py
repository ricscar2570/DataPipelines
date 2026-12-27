"""Transactional listening warehouse. Inputs are immutable JSON Lines partitions."""
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).parent
KEYS = ("event_id","ts_ms","listener","song","session_id","plan")
COLUMNS = ",".join(KEYS)
MAX_ID = 2**63-1


def connect(path):
    db = sqlite3.connect(path, timeout=60)
    db.executescript((ROOT/"schema.sql").read_text())
    return db


def catalog(path, artists, songs):
    """Only allow exact retries of existing catalog members."""
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for table, field, records in (("dim_artist","artist",artists), ("dim_song","song",songs)):
            for row in records:
                pk = row[0]
                old = db.execute(f"SELECT * FROM {table} WHERE {field}=?", (pk,)).fetchone()
                if old and old != tuple(row):
                    raise ValueError(f"{table} conflicting key {pk}")
                if not old:
                    db.execute(f"INSERT INTO {table} VALUES ({','.join('?'*len(row))})", row)


def parse(line):
    row = json.loads(line)
    if type(row) is not dict or set(row) != set(KEYS):
        raise ValueError("fields")
    values = tuple(row[k] for k in KEYS)
    if any(type(n) is not int or not 1 <= n <= MAX_ID for n in values[:5]):
        raise ValueError("key")
    if not 946684800000 <= values[1] < 4102444800000:
        raise ValueError("date")
    if values[-1] not in ("free","paid"):
        raise ValueError("plan")
    return values


def check(db):
    sql = db.execute
    stats = sql("""SELECT count(*),coalesce(sum(s.duration_ms),0)
                   FROM fact_play f JOIN dim_song s USING(song)""").fetchone()
    mart = sql("SELECT count(*),coalesce(sum(duration_ms),0) FROM plays").fetchone()
    expected = sql("SELECT coalesce(sum(accepted),0),coalesce(sum(rejected),0) FROM batches").fetchone()
    rejects = sql("SELECT count(*) FROM quarantine").fetchone()[0]
    if stats != mart or (stats[0], rejects) != expected or sql("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("reconciliation failed")
    if sql("""SELECT 1 FROM fact_play f JOIN dim_listener d USING(listener,valid_from)
              WHERE f.observed_plan<>d.plan OR ts_ms<valid_from OR ts_ms>=valid_to
                 OR f.day<>date(ts_ms/1000,'unixepoch') LIMIT 1""").fetchone():
        raise RuntimeError("temporal join failed")
    if sql("""SELECT 1 FROM (
                SELECT *,lead(valid_from) OVER w AS next_start,lag(plan) OVER w AS previous
                FROM dim_listener WINDOW w AS (PARTITION BY listener ORDER BY valid_from))
              WHERE next_start IS NOT valid_to OR plan=previous LIMIT 1""").fetchone():
        raise RuntimeError("invalid listener history")
    return dict(plays=stats[0], listening_ms=stats[1], rejected=rejects)


def load(path, label, lines, *, max_rejects=0):
    if not label or len(label)>128 or type(max_rejects) is not int or max_rejects<0:
        raise ValueError("invalid batch settings")
    with closing(connect(path)) as db, db:
        sql = db.execute
        sql("BEGIN IMMEDIATE")
        old = sql("SELECT seq,digest,accepted,duplicates,rejected FROM batches WHERE label=?", (label,)).fetchone()
        digest = hashlib.sha256()
        sql(f"CREATE TEMP TABLE stage(line INTEGER PRIMARY KEY,{COLUMNS})")
        sql("CREATE TEMP TABLE bad(line INTEGER PRIMARY KEY,reason)")
        count = 0

        def valid():
            nonlocal count
            for count, line in enumerate(lines,1):
                digest.update(len(line).to_bytes(8,"big"))
                digest.update(line)
                if old:
                    continue
                try:
                    values = parse(line)
                except (ValueError, RecursionError):
                    sql("INSERT INTO bad VALUES(?,'invalid')", (count,))
                else:
                    yield (count,*values)

        db.executemany("INSERT INTO stage VALUES(?,?,?,?,?,?,?)", valid())
        fingerprint = digest.hexdigest()
        if not count:
            raise ValueError("empty input")
        if old:
            if old[1]!=fingerprint:
                raise ValueError("changed input under existing batch label")
            return dict(seq=old[0],accepted=old[2],duplicates=old[3],rejected=old[4],replayed=True)
        sql("CREATE INDEX staged_event ON stage(event_id,line)")
        sql("""INSERT INTO bad SELECT line,'unknown_song' FROM stage s
               WHERE NOT EXISTS(SELECT 1 FROM dim_song d WHERE s.song=d.song)""")
        sql("DELETE FROM stage WHERE line IN (SELECT line FROM bad)")
        # Reject the complete transaction on conflicting identities, regardless of row order.
        if sql("""SELECT 1 FROM stage s JOIN fact_play f USING(event_id)
                  WHERE (s.ts_ms,s.listener,s.song,s.session_id,s.plan)<>
                        (f.ts_ms,f.listener,f.song,f.session_id,f.observed_plan)
                  UNION ALL
                  SELECT 1 FROM stage s JOIN stage t ON t.line=(SELECT min(line) FROM stage z WHERE z.event_id=s.event_id)
                  WHERE (s.ts_ms,s.listener,s.song,s.session_id,s.plan)<>
                        (t.ts_ms,t.listener,t.song,t.session_id,t.plan) LIMIT 1""").fetchone():
            raise ValueError("event ID collision")
        sql("""DELETE FROM stage WHERE EXISTS(SELECT 1 FROM fact_play f WHERE f.event_id=stage.event_id)
               OR line NOT IN (SELECT min(line) FROM stage GROUP BY event_id)""")
        if sql("""SELECT 1 FROM stage GROUP BY listener,ts_ms HAVING min(plan)<>max(plan)
                  UNION ALL SELECT 1 FROM stage s JOIN fact_play f USING(listener,ts_ms)
                  WHERE s.plan<>f.observed_plan LIMIT 1""").fetchone():
            raise ValueError("ambiguous listener plan")
        rejected = sql("SELECT count(*) FROM bad").fetchone()[0]
        if rejected>max_rejects:
            raise ValueError("reject budget exceeded")
        accepted = sql("SELECT count(*) FROM stage").fetchone()[0]
        duplicates = count-rejected-accepted
        seq = sql("""INSERT INTO batches(label,digest,input_rows,accepted,duplicates,rejected)
                     VALUES(?,?,?,?,?,?)""", (label,fingerprint,count,accepted,duplicates,rejected)).lastrowid
        sql("INSERT INTO quarantine SELECT ?,line,reason FROM bad",(seq,))
        sql("""INSERT OR IGNORE INTO dim_date
               SELECT DISTINCT d,substr(d,1,7),cast(strftime('%w',d) AS INTEGER)
               FROM (SELECT date(ts_ms/1000,'unixepoch') d FROM stage)""")
        sql("CREATE TEMP TABLE changed(listener INTEGER PRIMARY KEY)")
        sql("INSERT INTO changed SELECT DISTINCT listener FROM stage")
        sql("""INSERT INTO fact_play
               SELECT event_id,ts_ms,date(ts_ms/1000,'unixepoch'),listener,ts_ms,song,session_id,plan,?,line
               FROM stage""",(seq,))
        # executescript would implicitly commit the current transaction.
        for statement in (ROOT/"history.sql").read_text().split(";"):
            if statement.strip():
                sql(statement)
        check(db)
        return dict(seq=seq,accepted=accepted,duplicates=duplicates,rejected=rejected,replayed=False)
