"""Deterministic, anonymized fixtures for hour-aligned processing."""
import json
from datetime import datetime, timezone
from .core import catalog, load


def dimension_data(path):
    catalog(path, ((i,f"Artist {i}") for i in range(1,101)),
            ((i,1+(i-1)%100,f"Song {i}",120000+i) for i in range(1,1001)))


def generate(hour, count):
    if not 1 <= count <= 1000000:
        raise ValueError("outside supported hourly size")
    for i in range(count):
        listener = 1+i%10000
        yield (json.dumps(dict(event_id=hour+i,ts_ms=hour+i,listener=listener,
                              song=1+i%1000,session_id=hour+listener,
                              plan="paid" if (listener+hour//3600000)%5==0 else "free"))+"\n").encode()


def hourly(path, start, count=1000):
    dt = datetime.fromisoformat(start)
    if dt.tzinfo is None or dt.minute or dt.second or dt.microsecond or dt.utcoffset().total_seconds()%3600:
        raise ValueError("expected an aligned UTC hour")
    dt = dt.astimezone(timezone.utc)
    dimension_data(path)
    return load(path, "synthetic/"+dt.isoformat(),generate(int(dt.timestamp())*1000,count))
