from contextlib import closing
from pathlib import Path
import tempfile
import json
import unittest
from warehouse.core import connect, check
from warehouse.sparkify import import_logs, duration, integer, text


def lines(*records):
    return [json.dumps(row).encode() for row in records]


track=dict(artist_id="AR1", song_id="SO1", artist_name="Artist",title="Song", duration=123.4561)
play=dict(userId="007",sessionId=0,itemInSession=0,level="paid",song="Song",page="NextSong",
          firstName="not-persisted",userAgent="hidden",length=123.456,artist="Artist",ts=1704067200000)


class Adapter(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.p=Path(d.name)/"data"

    def test_adapter(self):
        entries=lines(play,play,dict(page="Home"),dict(play,itemInSession=1),dict(play,length=None),[])
        outcome=import_logs(self.p,"a",lines(track),entries,2)
        self.assertEqual(outcome,dict(seq=1,replayed=False,accepted=2,duplicates=1,rejected=2,ignored_pages=1))
        self.assertTrue(import_logs(self.p,"a",lines(track),entries,2)["replayed"])
        with closing(connect(self.p)) as db:
            self.assertEqual(check(db)["listening_ms"],246912)
        self.assertNotIn(b"not-persisted",self.p.read_bytes())

    def test_no_fanout(self):
        receipt=import_logs(self.p,"a",lines(track,dict(track,song_id="SO2")),lines(play),1)
        self.assertEqual(receipt["rejected"],1)
        self.assertEqual(receipt["accepted"],0)
        with self.assertRaises(ValueError):
            import_logs(self.p,"x",[],lines(play))
        with self.assertRaises(ValueError):
            import_logs(self.p,"x",lines(track),lines(dict(play,ts=1)))

    def test_input_ranges(self):
        for func,value in [(text," "), (integer,-1), (integer,True), (duration,"NaN"),(duration,0)]:
            with self.assertRaises(ValueError):
                func(value)
