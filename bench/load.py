"""Time synthetic JSONL ingestion, including validation, history and commit."""
import argparse
import json
import resource
import tempfile
import time
from contextlib import closing
from pathlib import Path
from warehouse.core import connect, check, load
from warehouse.demo import dimension_data, generate


def main(n):
    if n not in (10000,100000,1000000):
        raise ValueError("choose 10000, 100000 or 1000000")
    with tempfile.TemporaryDirectory() as d:
        path = Path(d)/"warehouse.sqlite"
        source = Path(d)/"hour.jsonl"
        dimension_data(path)
        with source.open("wb") as target:
            target.writelines(generate(1704067200000,n))
        def once():
            tick=time.perf_counter()
            with source.open("rb") as stream:
                outcome=load(path,"hour",stream)
            return outcome, time.perf_counter()-tick
        first, elapsed=once()
        replay, retry=once()
        assert not first["replayed"] and replay["replayed"] and first["seq"]==replay["seq"]
        with closing(connect(path)) as db:
            report=check(db)
            assert report == dict(plays=n, listening_ms=n*120000+n//1000*500500,rejected=0)
            assert db.execute("select count(*) from batches").fetchone()==(1,)
            assert db.execute("select count(*) from dim_listener").fetchone()==(10000,)
            assert db.execute("pragma integrity_check").fetchone()==("ok",)
        print(json.dumps({**report,"bytes":source.stat().st_size,"load_s":elapsed,
                          "rows_s":int(n/elapsed),"replay_s":retry,
                          "linux_peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows",type=int,nargs="?",default=100000)
    main(parser.parse_args().rows)
