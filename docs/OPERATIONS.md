# Operating the listening warehouse

## Runtime boundary

Run from the root of a clean checkout on Linux with Python 3.12. Input data, the SQLite writer, Airflow and the DuckDB publication directory must be on the same host. Use a private local filesystem with reliable file locking and space for the source, candidate, input extract and analytical spill. A publisher takes an exclusive lock per target and replaces the file on the same filesystem only after tests pass. Consumers open it read-only and reconnect after a release. The warehouse and report commits are separate. A failed publication can be retried without loading the input again.

The legacy course project remains in its original paths. The Airflow ignore rule excludes the old hourly Redshift DAG from discovery. Its old SQL scripts contain DROP TABLE. The historical Compose configuration mounts the old folders and is outside this setup. Do not execute those scripts against populated databases. No cloud credentials are required for the local workflow.

## Airflow integration test

Use separate Python environments because the orchestrator and dbt have different dependency constraints. Use a fresh directory for each test. The test asserts expected counts starting with an empty database.

```bash
set -eu
mkdir -p .local
export LAB=$(mktemp -d "$PWD/.local/lab.XXXXXX")
python3.12 -m venv "$LAB/analytics"
export ANALYTICS_PYTHON="$LAB/analytics/bin/python"
"$ANALYTICS_PYTHON" -m pip install -r analytics/requirements.txt
python3.12 -m venv "$LAB/scheduler"
source "$LAB/scheduler/bin/activate"
pip install apache-airflow==2.10.5 --constraint https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.12.txt
export AIRFLOW_HOME="$LAB/airflow"
export AIRFLOW__CORE__LOAD_EXAMPLES=false
export AIRFLOW__CORE__EXECUTOR=SequentialExecutor
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/orchestration"
export PYTHONPATH="$PWD"
export LISTENING_DB="$LAB/listening.sqlite"
export MART_PATH="$LAB/release.duckdb"
airflow db migrate
python -m bench.airflow_check
```

The test executes the DAG locally through dag.test for 01:00, 00:00 and 01:00 UTC. Expect 1,000 then 2,000 then 2,000 facts. Only the synthetic hourly generator is scheduled. File ingestion is an explicit CLI operation. Keep synthetic and real inputs in separate databases. Catchup is disabled and only one DAG run is active at a time.

## Failure playbook

| Symptom | Action | Evidence before release |
| --- | --- | --- |
| Identity conflict or reject budget exceeded | Inspect immutable input. Correct upstream and retry a rolled-back batch. | Failed fact transactions have no committed batch row. |
| Missing catalog reference | Supply a complete catalog, verify exact duration and artist spelling, then reload with a new label if rejects were already committed. | Check rejection counts and distinct accepted IDs. |
| Changed input under an existing label | Restore the original input. Use a new label for additions. Rebuild separately for corrections to an accepted fact. | Compare counts, timing and listening milliseconds by day and plan. |
| Process died while loading | Restart with the same label and input. SQLite rolls back any uncommitted transaction. | Run audit and check integrity before publication. |
| dbt or reconciliation failed | Keep serving the last valid file. Fix the source or models, then rerun the publisher. | All dbt checks pass and SQL totals agree. |
| Source diverges from release history | Rebuild to a different target and compare before switching consumers. | Prior batch sequence and canonical fingerprints must form a prefix. |

## Snapshot and restoration drill

```bash
python -m warehouse --db .local/listening.sqlite snapshot .local/snapshots/first.sqlite
python -m warehouse --db .local/snapshots/first.sqlite snapshot .local/restored.sqlite
python -m warehouse --db .local/restored.sqlite audit
```

The online SQLite backup API copies committed rows and checks database integrity and business invariants. A snapshot never overwrites an existing path. Replay partitions after the backup point using original labels. Publish to a new DuckDB file and independently compare affected aggregates. A local copy alone does not provide off-host disaster recovery.

## Privacy and capacity

Use synthetic data for demonstrations. The adapter omits names, user agents, location and other unrelated attributes. Stable numeric listener keys are pseudonyms, not anonymization. Files and backups are plaintext. Manage access, retention and deletion at the storage layer. A changed catalog record fails rather than silently rewriting history. The SQLite model supports one writer at a time. Full reconciliation reads the fact table at commit. A candidate publication extracts all accepted facts and copies the prior release. Only the daily activity model updates incrementally. The ranking and retention models rebuild to capture changes across dates.
