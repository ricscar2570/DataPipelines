#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for pass in 1 2; do
  python -m warehouse --db "$tmp/input.sqlite" ingest sample examples/songs.jsonl examples/events.jsonl
done
python -m warehouse --db "$tmp/input.sqlite" audit
python -m warehouse.publish "$tmp/input.sqlite" "$tmp/release.duckdb"
python -m warehouse.bi "$tmp/release.duckdb" "$tmp/bi"
python - "$tmp/bi" <<'PY'
import duckdb,sys,json
from pathlib import Path
folder=Path(sys.argv[1])
manifest=json.loads((folder/'manifest.json').read_text())
assert len(manifest)==3
with duckdb.connect() as db:
    totals=db.execute("select sum(plays),sum(listening_ms) from read_parquet(?)",
                      [str(folder/'daily_activity.parquet')]).fetchone()
    assert totals==(3,555000),totals
print('QUICKSTART PASS',totals)
PY
