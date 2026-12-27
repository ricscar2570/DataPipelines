import os
from contextlib import closing
from pathlib import Path

import pendulum
from airflow.models import DagBag
# Register the FAB foreign keys before dag.test clears an earlier run.
import airflow.providers.fab.auth_manager.models
from warehouse.core import connect, check


def main():
    bag = DagBag(dag_folder="orchestration",include_examples=False)
    assert not bag.import_errors, bag.import_errors
    assert set(bag.dags)=={"listening_hourly"}
    dag = bag.dags["listening_hourly"]
    assert DagBag(dag_folder="dags",include_examples=False).dags == {}
    for hour, expected in [(1,1000),(0,2000),(1,2000)]:
        result=dag.test(execution_date=pendulum.datetime(2024,1,1,hour,tz="UTC"))
        assert result.state=="success", result.state
        with closing(connect(os.environ["LISTENING_DB"])) as db:
            assert check(db)["plays"]==expected
        assert Path(os.environ["MART_PATH"]).is_file()
    print("AIRFLOW PASS: reverse backfill, retry and publication")


if __name__=="__main__":
    main()
