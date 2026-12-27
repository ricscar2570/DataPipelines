"""Export only aggregate marts to an immutable local Parquet release."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile


def export(source, folder):
    import duckdb
    source, folder=Path(source),Path(folder)
    if folder.exists():
        raise FileExistsError(folder)
    folder.parent.mkdir(parents=True,exist_ok=True)
    metadata={}
    with duckdb.connect(str(source),read_only=True) as db, tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage=Path(tmp)/"marts"
        stage.mkdir()
        for name in ("daily_activity","artist_rank","retention"):
            target=stage/(name+".parquet")
            db.sql("select * from "+name+" order by all").write_parquet(str(target),compression="zstd")
            difference=db.execute(f"""
                WITH restored AS (SELECT * FROM read_parquet(?))
                SELECT * FROM (
                  (SELECT * FROM {name} EXCEPT ALL SELECT * FROM restored)
                  UNION ALL
                  (SELECT * FROM restored EXCEPT ALL SELECT * FROM {name})
                ) AS differences LIMIT 1
            """,[str(target)])
            if difference.fetchone() is not None:
                raise RuntimeError("Parquet mismatch")
            with target.open("rb") as stream:
                metadata[name]=dict(rows=db.execute("select count(*) from read_parquet(?)",[str(target)]).fetchone()[0],
                                    sha256=hashlib.file_digest(stream,"sha256").hexdigest())
        (stage/"manifest.json").write_text(json.dumps(metadata,indent=2)+"\n")
        stage.rename(folder)
    return metadata


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("database")
    p.add_argument("folder")
    args=p.parse_args()
    print(export(args.database,args.folder))
