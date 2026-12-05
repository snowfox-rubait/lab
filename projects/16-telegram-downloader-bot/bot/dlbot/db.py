"""SQLite job queue with an enforced state machine. Survives reboots (WAL).

URLs are stored ENCRYPTED (Fernet) so DB files and backups never hold signed or
tokenised links in plaintext; only a redacted display form is stored in the clear.
Duplicate detection uses an HMAC of the normalised URL.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from cryptography.fernet import Fernet, InvalidToken

SCHEMA_VERSION = 1

STATES = ("queued", "downloading", "paused", "scanning", "clean", "quarantined", "failed", "cancelled")
TERMINAL = {"clean", "quarantined", "failed", "cancelled"}
ACTIVE = {"queued", "downloading", "paused", "scanning"}
ALLOWED: dict[str, set[str]] = {
    "queued": {"downloading", "paused", "cancelled", "failed"},
    "downloading": {"scanning", "failed", "paused", "cancelled", "queued"},
    "paused": {"queued", "cancelled", "failed"},
    "scanning": {"clean", "quarantined", "failed"},
    "failed": {"queued"},
    "cancelled": {"queued"},
    "clean": set(),
    "quarantined": set(),
}

_TRACKING = {"fbclid", "gclid", "igshid", "si", "feature", "ref", "ref_src", "mc_cid", "mc_eid"}


class IllegalTransition(Exception):
    pass


def normalize_url(url: str) -> str:
    """Stable key for duplicate detection (never displayed)."""
    u = url.strip()
    if u.lower().startswith("magnet:"):
        q = dict(parse_qsl(u[len("magnet:?"):], keep_blank_values=True))
        xt = q.get("xt", "")
        h = xt.rsplit(":", 1)[-1]
        if len(h) == 32:  # base32 -> hex
            try:
                h = base64.b32decode(h.upper()).hex()
            except Exception:  # noqa: BLE001
                pass
        return "btih:" + h.lower()
    p = urlsplit(u)
    host = (p.hostname or "").lower()
    raw_q = dict(parse_qsl(p.query, keep_blank_values=True))
    yt_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                "youtube-nocookie.com", "www.youtube-nocookie.com"}
    parts = [seg for seg in (p.path or "").split("/") if seg]
    vid = None
    if host in {"youtu.be", "www.youtu.be"} and parts:
        vid = parts[0]
    elif host in yt_hosts:
        if parts[:1] == ["watch"]:
            vid = raw_q.get("v")
        elif len(parts) >= 2 and parts[0] in {"shorts", "live", "embed", "v"}:
            vid = parts[1]
    if vid and all(ch.isalnum() or ch in "_-" for ch in vid):
        key = f"youtube:{vid}"
        if raw_q.get("list"):
            key += f":list:{raw_q['list']}"
        return key
    if host.startswith("www."):
        host = host[4:]
    scheme = "https" if p.scheme.lower() in {"http", "https"} else p.scheme.lower()
    port = f":{p.port}" if p.port and not ((p.scheme, p.port) in (("http", 80), ("https", 443))) else ""
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
         if not k.lower().startswith("utm_") and k.lower() not in _TRACKING]
    q.sort()
    return urlunsplit((scheme, host + port, p.path or "/", urlencode(q), ""))


class Crypto:
    def __init__(self, key: str):
        if not key:
            raise ValueError("DLBOT_DB_KEY is not set")
        self._f = Fernet(key.encode())
        self._hkey = hashlib.sha256(b"dlbot-url-hash:" + key.encode()).digest()

    def enc(self, text: str) -> bytes:
        return self._f.encrypt(text.encode())

    def dec(self, blob: bytes) -> str:
        try:
            return self._f.decrypt(blob).decode()
        except InvalidToken as e:
            raise ValueError("cannot decrypt (wrong DLBOT_DB_KEY?)") from e

    def url_hash(self, url: str) -> str:
        return hmac.new(self._hkey, normalize_url(url).encode(), hashlib.sha256).hexdigest()


@dataclass
class Job:
    id: int
    created: float
    updated: float
    state: str
    adapter: str
    url_display: str
    url_hash: str
    preset: str | None = None
    profile: str | None = None
    options: dict[str, Any] = field(default_factory=dict)
    dirname: str | None = None
    title: str | None = None
    size_total: int | None = None
    size_done: int = 0
    speed: float = 0.0
    eta: int | None = None
    progress_ts: float | None = None
    started: float | None = None
    finished: float | None = None
    attempts: int = 0
    error: str | None = None
    ext_id: str | None = None
    chat_id: int | None = None
    msg_id: int | None = None
    note: str | None = None


_COLS = ("id,created,updated,state,adapter,url_display,url_hash,preset,profile,options,dirname,title,"
         "size_total,size_done,speed,eta,progress_ts,started,finished,attempts,error,ext_id,chat_id,msg_id,note")

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created REAL NOT NULL, updated REAL NOT NULL,
  state TEXT NOT NULL, adapter TEXT NOT NULL,
  url_enc BLOB NOT NULL, url_hash TEXT NOT NULL, url_display TEXT NOT NULL,
  preset TEXT, profile TEXT, options TEXT NOT NULL DEFAULT '{}',
  dirname TEXT, title TEXT,
  size_total INTEGER, size_done INTEGER NOT NULL DEFAULT 0, speed REAL NOT NULL DEFAULT 0, eta INTEGER,
  progress_ts REAL, started REAL, finished REAL,
  attempts INTEGER NOT NULL DEFAULT 0, error TEXT, ext_id TEXT,
  chat_id INTEGER, msg_id INTEGER, note TEXT);
CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state);
CREATE INDEX IF NOT EXISTS jobs_hash ON jobs(url_hash);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER, ts REAL NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_job ON events(job_id, id);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS seen(url_hash TEXT PRIMARY KEY, job_id INTEGER, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS pending(
  token TEXT PRIMARY KEY, kind TEXT NOT NULL, payload BLOB NOT NULL, ts REAL NOT NULL);
"""


class DB:
    def __init__(self, path: str, crypto: Crypto):
        self.crypto = crypto
        self.c = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA synchronous=NORMAL")
        self.c.execute("PRAGMA foreign_keys=ON")
        self.c.executescript(SCHEMA)
        self.c.execute("INSERT OR IGNORE INTO meta(k,v) VALUES('schema',?)", (str(SCHEMA_VERSION),))
        self._refresh_url_hashes()

    def _refresh_url_hashes(self) -> None:
        """Recompute stored duplicate keys after normalize_url changes."""
        rows = self.c.execute("SELECT id,url_enc,url_hash,created FROM jobs ORDER BY id").fetchall()
        latest: dict[str, tuple[int, float]] = {}
        for r in rows:
            try:
                h = self.crypto.url_hash(self.crypto.dec(r["url_enc"]))
            except Exception:  # noqa: BLE001 - leave undecryptable legacy rows untouched
                h = r["url_hash"]
            if h != r["url_hash"]:
                self.c.execute("UPDATE jobs SET url_hash=? WHERE id=?", (h, r["id"]))
            latest[h] = (int(r["id"]), float(r["created"]))
        self.c.execute("DELETE FROM seen")
        for h, (jid, ts) in latest.items():
            self.c.execute("INSERT INTO seen(url_hash,job_id,ts) VALUES(?,?,?)", (h, jid, ts))

    # ---- meta -------------------------------------------------------------
    def meta_get(self, k: str, default: str | None = None) -> str | None:
        r = self.c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r["v"] if r else default

    def meta_set(self, k: str, v: str | None) -> None:
        if v is None:
            self.c.execute("DELETE FROM meta WHERE k=?", (k,))
        else:
            self.c.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))

    # ---- jobs ---------------------------------------------------------------
    def _row(self, r: sqlite3.Row | None) -> Job | None:
        if r is None:
            return None
        d = dict(r)
        d["options"] = json.loads(d.get("options") or "{}")
        return Job(**{k: d[k] for k in Job.__dataclass_fields__})  # type: ignore[arg-type]

    def create_job(self, *, url: str, display: str, adapter: str, preset: str | None = None,
                   profile: str | None = None, options: dict | None = None,
                   chat_id: int | None = None) -> Job:
        now = time.time()
        h = self.crypto.url_hash(url)
        cur = self.c.execute(
            "INSERT INTO jobs(created,updated,state,adapter,url_enc,url_hash,url_display,preset,profile,options,chat_id)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (now, now, "queued", adapter, self.crypto.enc(url), h, display, preset, profile,
             json.dumps(options or {}), chat_id),
        )
        jid = int(cur.lastrowid)
        self.c.execute("INSERT INTO seen(url_hash,job_id,ts) VALUES(?,?,?) ON CONFLICT(url_hash) DO UPDATE SET"
                       " job_id=excluded.job_id, ts=excluded.ts", (h, jid, now))
        self.event(jid, "state", "queued")
        return self.get(jid)  # type: ignore[return-value]

    def get(self, jid: int) -> Job | None:
        return self._row(self.c.execute(f"SELECT {_COLS} FROM jobs WHERE id=?", (jid,)).fetchone())

    def get_url(self, jid: int) -> str:
        r = self.c.execute("SELECT url_enc FROM jobs WHERE id=?", (jid,)).fetchone()
        if not r:
            raise KeyError(jid)
        return self.crypto.dec(r["url_enc"])

    def list(self, states: set[str] | tuple[str, ...] | None = None, limit: int = 50) -> list[Job]:
        if states:
            q = ",".join("?" * len(states))
            rows = self.c.execute(f"SELECT {_COLS} FROM jobs WHERE state IN ({q}) ORDER BY id LIMIT ?",
                                  (*states, limit)).fetchall()
        else:
            rows = self.c.execute(f"SELECT {_COLS} FROM jobs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._row(r) for r in rows]  # type: ignore[misc]

    def update(self, jid: int, **fields: Any) -> None:
        if not fields:
            return
        if "options" in fields:
            fields["options"] = json.dumps(fields["options"])
        fields["updated"] = time.time()
        cols = ",".join(f"{k}=?" for k in fields)
        self.c.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), jid))

    def set_state(self, jid: int, new: str, *, error: str | None = None, note: str | None = None) -> Job:
        job = self.get(jid)
        if job is None:
            raise KeyError(jid)
        if new not in ALLOWED.get(job.state, set()):
            raise IllegalTransition(f"job {jid}: {job.state} -> {new}")
        extra: dict[str, Any] = {"state": new}
        now = time.time()
        if new == "downloading" and not job.started:
            extra["started"] = now
        if new in TERMINAL:
            extra["finished"] = now
        if new == "queued":
            extra["finished"] = None
        if error is not None:
            extra["error"] = error
        if note is not None:
            extra["note"] = note
        self.update(jid, **extra)
        self.event(jid, "state", f"{job.state} -> {new}" + (f" ({error})" if error else ""))
        return self.get(jid)  # type: ignore[return-value]

    def find_duplicate(self, url: str) -> Job | None:
        """Most recent job with the same normalised URL (any state except a cancelled one)."""
        h = self.crypto.url_hash(url)
        r = self.c.execute(
            f"SELECT {_COLS} FROM jobs WHERE url_hash=? AND state NOT IN ('cancelled') ORDER BY id DESC LIMIT 1", (h,)
        ).fetchone()
        return self._row(r)

    def was_seen(self, url: str) -> bool:
        return self.c.execute("SELECT 1 FROM seen WHERE url_hash=?", (self.crypto.url_hash(url),)).fetchone() is not None

    # ---- events -------------------------------------------------------------
    def event(self, jid: int | None, kind: str, text: str, keep: int = 400) -> None:
        self.c.execute("INSERT INTO events(job_id,ts,kind,text) VALUES(?,?,?,?)", (jid, time.time(), kind, text[:500]))
        if jid is not None:
            self.c.execute("DELETE FROM events WHERE job_id=? AND id NOT IN "
                           "(SELECT id FROM events WHERE job_id=? ORDER BY id DESC LIMIT ?)", (jid, jid, keep))

    def events(self, jid: int, limit: int = 20) -> list[tuple[float, str, str]]:
        rows = self.c.execute("SELECT ts,kind,text FROM events WHERE job_id=? ORDER BY id DESC LIMIT ?",
                              (jid, limit)).fetchall()
        return [(r["ts"], r["kind"], r["text"]) for r in reversed(rows)]

    # ---- pending inline-button flows ---------------------------------------
    def pending_put(self, token: str, kind: str, payload: dict) -> None:
        self.c.execute("INSERT OR REPLACE INTO pending(token,kind,payload,ts) VALUES(?,?,?,?)",
                       (token, kind, self.crypto.enc(json.dumps(payload)), time.time()))

    def pending_get(self, token: str, max_age: float | None = None) -> tuple[str, dict] | None:
        r = self.c.execute("SELECT kind,payload,ts FROM pending WHERE token=?", (token,)).fetchone()
        if not r:
            return None
        if max_age is not None and time.time() - float(r["ts"]) > max_age:
            self.pending_delete(token)
            return None
        return r["kind"], json.loads(self.crypto.dec(r["payload"]))

    def pending_delete(self, token: str) -> None:
        self.c.execute("DELETE FROM pending WHERE token=?", (token,))

    def pending_pop(self, token: str) -> tuple[str, dict] | None:
        got = self.pending_get(token)
        if got is not None:
            self.pending_delete(token)
        return got

    def pending_gc(self, max_age: float = 86400) -> None:
        self.c.execute("DELETE FROM pending WHERE ts<?", (time.time() - max_age,))

    def close(self) -> None:
        self.c.close()
