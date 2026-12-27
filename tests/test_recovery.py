import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, closing
from pathlib import Path
from unittest.mock import patch
from warehouse.__main__ import main
from warehouse.core import connect
from warehouse.recovery import snapshot


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.db=self.root/"listening.sqlite"

    def run_cli(self, *args):
        buf=io.StringIO()
        with patch.object(sys,"argv",["warehouse","--db",str(self.db),*map(str,args)]), redirect_stdout(buf):
            main()
        return json.loads(buf.getvalue())

    def test_hot_snapshot_restore_replay(self):
        backup=self.root/"snapshots"/"one.sqlite"
        restored=self.root/"restored.sqlite"
        with self.assertRaises(FileNotFoundError):
            self.run_cli("audit")
        with self.assertRaises(FileNotFoundError):
            self.run_cli("snapshot",backup)
        self.run_cli("demo","2024-01-01T00:00:00Z")
        with closing(connect(self.db)) as active:
            active.execute("BEGIN")
            active.execute("UPDATE fact_play SET observed_plan='broken'")
            self.assertEqual(self.run_cli("snapshot",backup)["plays"],1000)
            active.rollback()
        with self.assertRaises(FileExistsError):
            self.run_cli("snapshot",backup)
        self.run_cli("demo","2024-01-01T01:00:00Z")
        expected=self.run_cli("audit")
        snapshot(backup,restored)
        self.db=restored
        self.assertEqual(self.run_cli("audit")["plays"],1000)
        self.run_cli("demo","2024-01-01T01:00:00Z")
        self.assertEqual(self.run_cli("audit"),expected)

    def test_corrupt_snapshot_rejected(self):
        self.run_cli("demo","2024-01-01T00:00:00Z")
        target=self.root/"bad.sqlite"
        with closing(connect(self.db)) as db,db:
            db.execute(
                "UPDATE fact_play SET observed_plan='broken'")
        with self.assertRaises(RuntimeError):
            snapshot(self.db,target)
        self.assertFalse(target.exists())

    def test_local_files(self):
        source=Path("examples")
        outcome=self.run_cli("ingest","fixture",source/"songs.jsonl",source/"events.jsonl")
        self.assertEqual(outcome["accepted"],3)
        self.assertEqual(outcome["ignored_pages"],1)
        self.assertEqual(self.run_cli("audit")["listening_ms"],555000)
        with closing(connect(self.db)) as db:
            rows=db.execute("select distinct year,month,day_of_month,hour from dim_time order by 1,2").fetchall()
            self.assertEqual(rows,[(2024,1,31,23),(2024,2,1,0)])
