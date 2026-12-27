"""Translate local Sparkify-shaped inputs. Drop direct identifiers before staging."""
import hashlib
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from .core import catalog, load


def identifier(*parts):
    encoded = json.dumps(parts,ensure_ascii=True,separators=(",",":")).encode()
    return int.from_bytes(hashlib.sha256(encoded).digest()[:8],"big") >> 1 or 1


def text(s):
    if not isinstance(s,str) or not s.strip():
        raise ValueError("missing text")
    return s.strip()


def duration(value):
    try:
        n = Decimal(str(value))
        if not n.is_finite() or not 0 < n <= 86400:
            raise ValueError("duration")
        return int((n*1000).to_integral_value(rounding=ROUND_HALF_UP))
    except InvalidOperation as exc:
        raise ValueError("duration") from exc


def integer(value, minimum=1):
    if type(value) is str and value.isascii() and value.isdigit():
        value = int(value)
    if type(value) is not int or value < minimum or value >= 2**63:
        raise ValueError("integer")
    return value


def import_logs(path, label, tracks, events, max_rejects=0):
    artists, songs, lookup = set(),set(),{}
    for raw in tracks:
        r = json.loads(raw)
        artist = identifier("artist",text(r["artist_id"]))
        song = identifier("song",text(r["song_id"]))
        name, title, ms = text(r["artist_name"]),text(r["title"]),duration(r["duration"])
        artists.add((artist,name))
        songs.add((song,artist,title,ms))
        lookup.setdefault((title,name,ms),set()).add(song)
    if not songs:
        raise ValueError("empty catalog")
    catalog(path,sorted(artists),sorted(songs))
    ignored = 0

    def convert():
        nonlocal ignored
        for line in events:
            try:
                r = json.loads(line)
                if not isinstance(r,dict) or not text(r["page"]):
                    raise ValueError("page")
                if r["page"] != "NextSong":
                    ignored += 1
                    continue
                choices = lookup.get((text(r["song"]),text(r["artist"]),duration(r["length"])),set())
                if len(choices)!=1:
                    raise ValueError("unmatched or ambiguous song")
                listener = identifier("listener",integer(r["userId"]))
                session, ts = integer(r["sessionId"],0),integer(r["ts"])
                event_id = identifier("play",listener,session,integer(r["itemInSession"],0),ts)
                result = dict(event_id=event_id,ts_ms=ts,listener=listener,song=next(iter(choices)),
                              session_id=identifier("session",listener,session),plan=r["level"])
            except (TypeError,KeyError,ValueError,RecursionError):
                yield b"{}"
            else:
                yield json.dumps(result,sort_keys=True).encode()

    receipt = load(path,label,convert(),max_rejects=max_rejects)
    return dict(receipt, ignored_pages=ignored)
