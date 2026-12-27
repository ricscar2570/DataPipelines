import json
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from warehouse.core import catalog, load, connect, check
from warehouse.demo import hourly, generate

T = 1704067200000


def row(event, offset=0, plan="free", user=7, song=1):
    return json.dumps(dict(event_id=event,ts_ms=T+offset,listener=user,
                           song=song,session_id=12,plan=plan)).encode()


class Warehouse(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"data.sqlite"
        catalog(self.path, [(1,"Artist")], [(1,1,"Song",100)])

    def query(self, q):
        with closing(connect(self.path)) as db:
            return db.execute(q).fetchall()

    def test_batch_and_event_replay(self):
        batch = [row(1),row(1)]
        result = load(self.path,"a",batch)
        self.assertEqual(result,dict(seq=1,replayed=False,accepted=1,duplicates=1,rejected=0))
        self.assertTrue(load(self.path,"a",batch)["replayed"])
        self.assertEqual(load(self.path,"b",batch)["duplicates"],2)
        with self.assertRaisesRegex(ValueError,"changed input"):
            load(self.path,"a",[row(2)])
        self.assertEqual(self.query("SELECT count(*) FROM plays"),[(1,)])

    def test_late_plan_rekeys_only_correct_interval(self):
        load(self.path,"a",[row(1),row(3,30,"paid"),row(4,40),row(5,50,user=8)])
        load(self.path,"b",[row(2,20,"paid")])
        self.assertEqual(self.query("SELECT * FROM dim_listener ORDER BY listener,valid_from"),
          [(7,T,T+20,"free"),(7,T+20,T+40,"paid"),(7,T+40,None,"free"),(8,T+50,None,"free")])
        self.assertEqual(self.query("SELECT event_id,valid_from FROM fact_play ORDER BY event_id"),
                         [(1,T),(2,T+20),(3,T+20),(4,T+40),(5,T+50)])

    def test_random_partitions_equal_full_refresh(self):
        data = [row(i+1,i*6000000,"paid" if i%7<3 else "free",i%13+1) for i in range(500)]
        other = self.path.with_name("full.sqlite")
        catalog(other,[(1,"Artist")],[(1,1,"Song",100)])
        load(other,"full",data)
        random.Random(37).shuffle(data)
        for i in range(0,len(data),25):
            load(self.path,str(i),data[i:i+25])
        with closing(connect(other)) as full:
            for query in ["SELECT * FROM dim_listener ORDER BY 1,2",
                          "SELECT event_id,valid_from FROM fact_play ORDER BY 1",
                          "SELECT day,plan,plays,listeners,listening_ms FROM daily_activity ORDER BY 1,2"]:
                self.assertEqual(full.execute(query).fetchall(),self.query(query))

    def test_strict_budget_and_redaction(self):
        data = [b'{"email":"sensitive@example.org"}', b'bad', row(1,song=2), row(True),
                row(2,-T),row(3,plan="other"),row(4)]
        with self.assertRaisesRegex(ValueError,"budget"):
            load(self.path,"a",data)
        self.assertEqual(self.query("SELECT * FROM batches"),[])
        self.assertEqual(load(self.path,"a",data,max_rejects=6)["rejected"],6)
        self.assertEqual(self.query("SELECT reason,count(*) FROM quarantine GROUP BY reason"),
                         [("invalid",5),("unknown_song",1)])
        self.assertNotIn(b"sensitive",self.path.read_bytes())

    def test_bad_arguments(self):
        for label,lines in [("",[row(1)]),("a",[])]:
            with self.assertRaises(ValueError):
                load(self.path,label,lines)
        with self.assertRaises(ValueError):
            next(generate(T,0))
        with self.assertRaises(ValueError):
            hourly(self.path,"2024-01-01T00:01:00Z")

    def test_conflicts_rollback(self):
        load(self.path,"start",[row(1)])
        for records in [[row(1,1)],[row(2),row(2,1)],[row(2,0,"paid")],
                        [row(3,30),row(4,30,"paid")]]:
            with self.assertRaises(ValueError):
                load(self.path,"bad",records)
        self.assertEqual(self.query("SELECT count(*) FROM batches"),[(1,)])

    def test_serial_writers(self):
        with ThreadPoolExecutor(6) as pool:
            receipts = list(pool.map(lambda _: load(self.path,"a",[row(1)]),range(12)))
        self.assertEqual(sum(not r["replayed"] for r in receipts),1)
        self.assertEqual(self.query("SELECT count(*) FROM fact_play"),[(1,)])

    def test_crash_before_commit(self):
        load(self.path,"first",[row(1)])
        program = """from warehouse import core
import os,sys
core.check=lambda db: os._exit(37)
core.load(sys.argv[1],"second",[sys.argv[2].encode()])"""
        result = subprocess.run([sys.executable,"-c",program,str(self.path),row(2,20,"paid").decode()])
        self.assertEqual(result.returncode,37)
        self.assertEqual(self.query("SELECT * FROM dim_listener"),[(7,T,None,"free")])
        self.assertEqual(load(self.path,"second",[row(2,20,"paid")])["seq"],2)
        self.assertEqual(self.query("PRAGMA integrity_check"),[("ok",)])

    def test_catalog_atomicity(self):
        with self.assertRaises(ValueError):
            catalog(self.path,[(2,"New")],[(1,1,"Conflict",1)])
        with self.assertRaises(sqlite3.IntegrityError):
            catalog(self.path,[],[(2,77,"Unknown",1)])
        self.assertEqual(self.query("SELECT * FROM dim_artist"),[(1,"Artist")])

    def test_corruption_gates(self):
        load(self.path,"a",[row(1),row(2,10,"paid")])
        for mutation in ["UPDATE batches SET accepted=0,duplicates=2",
                         "UPDATE fact_play SET observed_plan='unknown'",
                         "UPDATE dim_listener SET valid_to=valid_to+1 WHERE valid_to IS NOT NULL"]:
            with closing(connect(self.path)) as db:
                db.execute(mutation)
                with self.assertRaises(RuntimeError):
                    check(db)

    def test_hourly_utc(self):
        path = self.path.with_name("hours.sqlite")
        hourly(path,"2024-01-01T00:00:00Z")
        self.assertTrue(hourly(path,"2024-01-01T01:00:00+01:00")["replayed"])
        with closing(connect(path)) as db:
            self.assertEqual(check(db)["plays"],1000)
