"""Integration with actual DuckDB + dbt and a failed release injected before the swap."""
import hashlib
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
from warehouse.demo import hourly
from warehouse.bi import export
from warehouse.publish import publish
from bench.analytics import snapshot


def main():
    with tempfile.TemporaryDirectory() as d:
        db=Path(d)/"raw.sqlite"
        target=Path(d)/"publish.duckdb"
        hourly(db,"2024-02-01T01:00:00Z")
        publish(db,target)
        digest=hashlib.sha256(target.read_bytes()).digest()
        hourly(db,"2024-01-31T23:00:00Z")
        with patch("warehouse.publish.subprocess.run", side_effect=subprocess.CalledProcessError(1,"dbt")):
            try:
                publish(db,target)
            except subprocess.CalledProcessError:
                pass
            else:
                raise AssertionError("candidate failure ignored")
        assert hashlib.sha256(target.read_bytes()).digest()==digest
        publish(db,target)
        released=snapshot(target)
        assert sum(r[2] for r in released[0])==2000
        assert released[1][-1][1:]==(1,1000,1.0),released[1]
        previous=Path(d)/"alternate.sqlite"
        hourly(previous,"2024-03-01T00:00:00Z")
        try:
            publish(previous,target)
        except ValueError as exc:
            assert "extension" in str(exc)
        else:
            raise AssertionError("replaced history allowed")
        assert snapshot(target)==released
        parquet=Path(d)/"report-v1"
        manifest=export(target,parquet)
        assert [m["rows"] for m in manifest.values()]==list(map(len,released))
        try:
            export(target,parquet)
        except FileExistsError:
            pass
        else:
            raise AssertionError("existing report replaced")
        print("PARQUET PASS",manifest)
        print("PUBLISH PASS: old release preserved, late January corrected, divergent input blocked")


if __name__=="__main__":
    main()
