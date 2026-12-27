"""Build and validate a private analytical snapshot, then atomically replace the public file."""
import argparse
import csv
import fcntl
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from .core import check, connect

ROOT = Path(__file__).resolve().parents[1]


def publish(source, target):
    import duckdb
    source, target = Path(source).resolve(), Path(target).resolve()
    if not source.is_file() or source == target or target.suffix != ".duckdb":
        raise ValueError("expected separate SQLite source and DuckDB target")
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(str(target)+".lock","a") as lock, tempfile.TemporaryDirectory(dir=target.parent) as temp:
        fcntl.flock(lock, fcntl.LOCK_EX)
        stage = Path(temp)/"candidate.duckdb"
        if target.exists():
            shutil.copyfile(target,stage)
        extract = Path(temp)/"plays.csv"
        with closing(connect(source)) as db:
            db.execute("BEGIN")
            metrics = check(db)
            if not metrics["plays"]:
                raise ValueError("empty source")
            with extract.open("w",newline="") as out:
                csv.writer(out).writerows(db.execute(
                    "SELECT event_id,day,listener,artist,plan,duration_ms,batch_seq FROM plays"))
            baseline = db.execute("SELECT * FROM daily_activity ORDER BY day,plan").fetchall()
            batches = db.execute("SELECT seq,digest FROM batches ORDER BY seq").fetchall()
        with duckdb.connect(str(stage)) as dest:
            dest.execute("create schema if not exists raw")
            dest.execute("create table if not exists raw.audit(seq bigint primary key, digest varchar)")
            prior = dest.sql("select * from raw.audit order by seq").fetchall()
            if prior != batches[:len(prior)]:
                raise ValueError("source is not an extension of the last release")
            if len(prior)<len(batches):
                dest.executemany("insert into raw.audit values (?,?)",batches[len(prior):])
            dest.execute("""create or replace table raw.plays(event_id bigint, day date,
                         listener bigint, artist bigint, plan varchar, duration_ms bigint, batch_seq bigint)""")
            dest.execute("COPY raw.plays FROM '"+str(extract).replace("'","''")+"' (HEADER false, FORMAT CSV)")
        subprocess.run([str(Path(sys.executable).parent/"dbt"),"build","--profiles-dir","."],
                       cwd=ROOT/"analytics", check=True, env={**os.environ,"MART_PATH":str(stage),
                       "DBT_SEND_ANONYMOUS_USAGE_STATS":"false","DBT_TARGET_PATH":str(Path(temp)/"target"),
                       "DBT_LOG_PATH":str(Path(temp)/"logs")})
        with duckdb.connect(str(stage),read_only=True) as db:
            actual = db.sql("""select cast(day as varchar),plan,plays,listeners,listening_ms,last_batch
                               from daily_activity order by day,plan""").fetchall()
            if actual != baseline:
                raise RuntimeError("daily reconciliation failed")
        os.replace(stage,target)
        return metrics


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("target")
    args=p.parse_args()
    print(publish(args.source,args.target))
