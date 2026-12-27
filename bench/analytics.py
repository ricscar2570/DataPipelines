"""Synthetic SQL workload using the same grain and schema as the warehouse export."""
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[1]
COUNT = 10_000_000


def build(path, full=False):
    args = ["dbt", "build", "--profiles-dir", "."]
    if full:
        args.append("--full-refresh")
    subprocess.run(args, cwd=ROOT / "analytics", check=True,
                   env={**os.environ, "MART_PATH": str(path), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"})


def snapshot(path):
    with duckdb.connect(str(path), read_only=True) as db:
        return [db.sql(f"select * from {model} order by all").fetchall()
                for model in ["daily_activity", "retention", "artist_rank"]]


def main():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "scale.duckdb"
        with duckdb.connect(str(path)) as db:
            db.execute("set threads=2; set memory_limit='2GB'; create schema raw")
            db.execute(f"""create table raw.plays as
              select i as event_id, (date '2024-01-01'+(i%100)::integer) as day,
                     ((i*97 + i//100)%500000)::bigint as listener,
                     (i//100%1000)::bigint as artist,
                     case when (i//100)%5=0 then 'paid' else 'free' end as plan,
                     (120000+i%1000)::bigint as duration_ms, 1::bigint as batch_seq
              from range({COUNT}) t(i)""")
        start = time.monotonic()
        build(path)
        first = time.monotonic()-start
        with duckdb.connect(str(path)) as db:
            db.execute(f"insert into raw.plays values ({COUNT},'2024-01-01',-1,12,'paid',1000,2)")
        start = time.monotonic()
        build(path)
        late = time.monotonic()-start
        actual = snapshot(path)
        assert sum(r[2] for r in actual[0]) == COUNT+1
        assert sum(r[4] for r in actual[0]) == COUNT*120000+499500*(COUNT//1000)+1000
        build(path, full=True)
        assert actual == snapshot(path)
        print("SCALE PASS", json.dumps(dict(input_rows=COUNT, late=1, initial_build_seconds=first,
                                          incremental_build_seconds=late, mart_rows=list(map(len,actual)))))


if __name__ == "__main__":
    main()
