"""Airflow 2.10.5, single local host. The interval start is the retry identity."""
import os
from pathlib import Path
import pendulum
from airflow.decorators import dag, task


@dag(dag_id="listening_hourly", start_date=pendulum.datetime(2024,1,1,tz="UTC"),
     schedule="@hourly", catchup=False, max_active_runs=1, default_args={"retries":1})
def listening():
    @task
    def ingest(interval):
        from warehouse.demo import hourly
        return hourly(Path(os.environ["LISTENING_DB"]), interval)

    @task
    def reconcile(receipt):
        from contextlib import closing
        from warehouse.core import connect, check
        with closing(connect(os.environ["LISTENING_DB"])) as db:
            stats = check(db)
            if receipt["accepted"] != 1000 or receipt["rejected"] or stats["plays"] < 1000:
                raise ValueError("unexpected synthetic hour")
            return stats

    @task
    def publish(stats):
        import subprocess
        import sys
        python = os.environ.get("ANALYTICS_PYTHON", sys.executable)
        subprocess.run([python, "-m", "warehouse.publish", os.environ["LISTENING_DB"],
                        os.environ["MART_PATH"]], check=True)
        return stats

    publish(reconcile(ingest("{{ data_interval_start.isoformat() }}")))


listening_dag = listening()
