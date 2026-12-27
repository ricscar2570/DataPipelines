# Reproducible measurements

## JSON Lines to SQLite

The [five recorded runs](ingestion.jsonl) used Linux x86-64, CPython 3.12.16 and SQLite 3.55.0 on shared hardware. Each fresh process generated a synthetic input file and catalog, then timed reading, parsing, staging, dimensional loading, reconciliation and durable commit. The interval excludes input generation, initial catalog creation and post-run integrity checks. Repeat with `python -m bench.load 1000000`. Use 10000 or 100000 for smaller runs.

| Events | Load seconds | Rows per second | Identical file retry, seconds |
| ---: | ---: | ---: | ---: |
| 10,000 | 0.206 | 48,504 | 0.005 |
| 100,000 | 2.407 | 41,550 | 0.054 |
| 1,000,000 | 37.502 | 26,665 | 0.524 |
| 1,000,000 | 32.777 | 30,509 | 0.425 |
| 1,000,000 | 29.147 | 34,308 | 0.406 |

Median at one million rows was 32.777 seconds. Each full run read 127,782,400 bytes, produced 10,000 listener versions and 120,500,500,000 nominal milliseconds with zero rejects. A replay hashes the full file and returns the original receipt. No new facts or batch are created. Peak process RSS is recorded in KiB and excludes the OS file cache. The test uses a regular distribution and one subscription state per listener. Separate randomized tests cover changes, late partitions and failures.

## DuckDB and dbt

[Recorded CI execution](https://github.com/ricscar2570/DataPipelines/actions/runs/52092587585/job/161074626354) ran `python -m bench.analytics` on synthetic data generated directly in DuckDB. Timings include dbt process startup, model materialization and tests. The initial build of 10,000,000 rows took 6.451 seconds. The next build after one late event took 4.318 seconds. Daily activity is incremental. Both other models rebuild. All 200 daily rows, 100,000 artist rankings and four cohort rows matched the subsequent full refresh. Three models and twelve data tests passed on each build.

This workload starts after ingestion. The input is generated over 100 dates. It exercises analytical scans at a different scale from the SQLite benchmark. Wall times are observations on shared machines and do not establish service guarantees.

## Regression gates

The workflow checks three paths independently. The warehouse job covers ingestion, history, retries, failure injection, backup and restore. The analytics job covers the scale comparison, failure-safe publication and the three-file Parquet export. The orchestration job runs an out-of-order backfill and retry through an actual Airflow DAG. Coverage is measured for core, demo, CLI, adapter and recovery modules only. Publishing, SQL and orchestration are integration-tested separately.
