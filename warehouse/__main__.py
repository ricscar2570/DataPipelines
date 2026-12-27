import argparse
from contextlib import closing
import json
from pathlib import Path
from .core import check, connect
from .demo import hourly
from .sparkify import import_logs


def main():
    parser = argparse.ArgumentParser(description="Local listening warehouse")
    parser.add_argument("--db", type=Path, default=Path(".local/listening.sqlite"))
    commands = parser.add_subparsers(dest="action",required=True)
    demo = commands.add_parser("demo")
    demo.add_argument("hour")
    demo.add_argument("--rows",type=int,default=1000)
    ingest = commands.add_parser("ingest")
    ingest.add_argument("label")
    ingest.add_argument("songs",type=Path)
    ingest.add_argument("events",type=Path)
    ingest.add_argument("--max-rejects",type=int,default=0)
    commands.add_parser("audit")
    commands.add_parser("snapshot").add_argument("target",type=Path)
    options = parser.parse_args()
    options.db.parent.mkdir(exist_ok=True,parents=True)
    if options.action=="snapshot":
        from .recovery import snapshot
        receipt=snapshot(options.db,options.target)
    elif options.action=="demo":
        receipt=hourly(options.db,options.hour,options.rows)
    elif options.action=="ingest":
        with options.songs.open("rb") as songs,options.events.open("rb") as events:
            receipt=import_logs(options.db,options.label,songs,events,options.max_rejects)
    else:
        if not options.db.is_file():
            raise FileNotFoundError(options.db)
        with closing(connect(options.db)) as db:
            db.execute("BEGIN")
            receipt=dict(check(db),history=db.execute("select count(*) from dim_listener").fetchone()[0],
                         batches=db.execute("select count(*) from batches").fetchone()[0],
                         reasons=dict(db.execute("select reason,count(*) from quarantine group by reason")))
    print(json.dumps(receipt))


if __name__=="__main__":
    main()
