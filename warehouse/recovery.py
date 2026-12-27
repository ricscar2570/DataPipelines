"""Consistent SQLite copy. Publishing a snapshot never replaces an existing path."""
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from .core import check


def snapshot(source, target):
    source, target = Path(source).resolve(), Path(target).absolute()
    if not source.is_file():
        raise FileNotFoundError(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        candidate = Path(temp)/"copy.sqlite"
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as src, \
                closing(sqlite3.connect(candidate)) as dest:
            src.backup(dest)
            dest.execute("PRAGMA journal_mode=DELETE")
            if dest.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                raise RuntimeError("invalid SQLite snapshot")
            result = check(dest)
        candidate.chmod(0o600)
        os.link(candidate,target)
    return result
