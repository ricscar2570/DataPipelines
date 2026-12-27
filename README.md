# DataPipelines · Listening warehouse

An offline reference implementation of enterprise data warehousing and analytics engineering for music playback. An hourly Airflow DAG loads synthetic partitions, reconciles listener history, then publishes tested dbt models to DuckDB. A separate CLI accepts Sparkify-shaped JSON Lines. The complete verification workflow uses local storage on GitHub runners and never deploys to AWS.

**[CI runs](https://github.com/ricscar2570/DataPipelines/actions/workflows/warehouse.yml) · [Measurements](evidence/README.md) · [Data contract](docs/CONTRACT.md) · [Recovery and Airflow](docs/OPERATIONS.md)**

## Reproduce the sample

Use Linux with Python 3.12. Start at the repository root in a fresh checkout. The first three commands use only the standard library.

```bash
python -m warehouse ingest sample examples/songs.jsonl examples/events.jsonl
python -m warehouse ingest sample examples/songs.jsonl examples/events.jsonl
python -m warehouse audit
```

The example spans midnight UTC on January 31. One listener switches from free to paid. Expect three plays, two listeners, three historical versions, one ignored navigation event, 555,000 nominal milliseconds and no rejects. Repeating the input leaves a single batch.

For local business intelligence, build and verify three aggregate tables. The last command requires a new output directory.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r analytics/requirements.txt
python -m warehouse.publish .local/listening.sqlite .local/release.duckdb
python -m warehouse.bi .local/release.duckdb .local/bi-v1
```

Open daily_activity.parquet, artist_rank.parquet and retention.parquet in a Parquet-capable BI tool. The accompanying manifest records row counts and checksums. The export verifies multiset equality before publishing. To exercise the whole path in a disposable directory, run `bash bench/quickstart.sh` with that environment active.

## Architecture

```mermaid
flowchart TD
    A["Airflow · synthetic hour"] --> C["Canonical plays"]
    B["Local song and event files"] --> C
    C --> D["Validation and event identity"]
    D --> E["Quarantine counts and ordinals"]
    D --> F["SQLite · facts and dimensions"]
    F --> G["Reconciliation and commit"]
    G --> H["Private DuckDB candidate"]
    H --> I["dbt contracts and tests"]
    I --> J["Atomic publication"]
    J --> K["Verified Parquet reports"]
```

| Decision | Behavior |
| --- | --- |
| Identity and replay | Batch label plus fingerprint and immutable event ID. A changed payload for one ID aborts the transaction. |
| Dimensional modeling | Artist, song, UTC calendar and time, and type 2 listener history. Only listeners touched by a new batch have their history recomputed. Late facts can move an earlier boundary. |
| Incremental reporting | The daily mart replaces affected days using ingestion sequence, including late arrivals. Ranking and cohort retention rebuild. The publisher performs a full source extraction and keeps the previous release until checks pass. |
| Quality and recovery | The zero-reject default, row counts, duration totals, foreign keys and temporal joins are checked before commit. Recovery tests include a forced process exit, live backup, restoration and partition replay. |

## Analytical example

The business question is whether more listeners are choosing the paid tier over time. Compare activity by observed plan without adding distinct counts across tiers. This query measures the share of playback events on the paid tier. It cannot establish subscription conversions or revenue.

```sql
select day, sum(plays) as total_plays,
       round(100.0 * sum(case when plan='paid' then plays else 0 end)
             / nullif(sum(plays),0), 2) as paid_play_share_pct
from daily_activity
group by day
order by day;
```

The sample yields 0% on January 31 and 50% on February 1. See the [measure definitions](docs/CONTRACT.md) for time and cohort semantics.

## Verification

```bash
python -m unittest discover -s tests -v
python -m bench.load 1000000
python -m bench.analytics
python -m bench.publication_check
```

The analytical checks require the dbt environment. To run Airflow in its own environment follow the [operations guide](docs/OPERATIONS.md). The single-host design intentionally limits concurrent writers. Availability across hosts, production security controls, cloud scaling and AWS performance are outside the tested scope.

## Project lineage

This work extends an educational repository. [Original Redshift exercise and README](https://github.com/ricscar2570/DataPipelines/tree/76fd0fcf22b90b6bea39203c6146c0137db3f524). Original SQL, DAGs, operators, Compose configuration and [license notice](LICENSE.md) are preserved. The old scheduled DAG executes destructive DDL. It is excluded from discovery by dags/.airflowignore. The new DAG lives under orchestration/ and needs the configuration above. Do not run historical DDL on a populated warehouse. The old AWS path was not exercised.
