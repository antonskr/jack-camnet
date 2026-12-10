#!/usr/bin/env python3
"""SQLite store for collected cameras.

The server and camcollect.py share it. Curated targets.json is imported once
on first open, so the old hand-made list keeps working.
"""
import json
import os
import sqlite3
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(ROOT, ".cache", "cams.db")
THUMBS = os.path.join(ROOT, ".cache", "thumbs")
SEED = os.path.join(ROOT, "targets.json")

SCHEMA = """
CREATE TABLE IF NOT EXISTS cams (
  id TEXT PRIMARY KEY, host TEXT NOT NULL, port INTEGER NOT NULL,
  url TEXT, path TEXT, kind TEXT NOT NULL DEFAULT 'jpeg',
  label TEXT DEFAULT '', state TEXT NOT NULL DEFAULT 'new', realm TEXT DEFAULT '',
  shot TEXT DEFAULT '', user TEXT DEFAULT '', pass TEXT DEFAULT '',
  country TEXT DEFAULT '', region TEXT DEFAULT '', city TEXT DEFAULT '',
  isp TEXT DEFAULT '', lat REAL, lon REAL, source TEXT DEFAULT '',
  first_seen INTEGER, last_seen INTEGER, fail INTEGER DEFAULT 0,
  tries INTEGER DEFAULT 0, note TEXT DEFAULT '', desc TEXT DEFAULT '',
  phash INTEGER DEFAULT NULL, svc TEXT DEFAULT '', svc_banner TEXT DEFAULT '',
  shell INTEGER DEFAULT 0, caps TEXT DEFAULT '', stage TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS cams_state ON cams(state, last_seen DESC);
"""


def connect(path=None):
    path = path or DB
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.makedirs(THUMBS, exist_ok=True)
    con = sqlite3.connect(path, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(cams)")}
    if "desc" not in have:
        con.execute("ALTER TABLE cams ADD COLUMN desc TEXT DEFAULT ''")
    if "phash" not in have:
        con.execute("ALTER TABLE cams ADD COLUMN phash INTEGER")
    for extra, kind in (("svc", "TEXT DEFAULT ''"), ("svc_banner", "TEXT DEFAULT ''"),
                        ("shell", "INTEGER DEFAULT 0"), ("caps", "TEXT DEFAULT ''"),
                        ("stage", "TEXT DEFAULT ''")):
        if extra not in have:
            con.execute(f"ALTER TABLE cams ADD COLUMN {extra} {kind}")
    return con


def thumb_path(cid):
    return os.path.join(THUMBS, cid + ".jpg")


def import_seed(con, path=SEED):
    if con.execute("SELECT count(*) FROM cams").fetchone()[0]:
        return 0
    if not os.path.exists(path):
        return 0
    with open(path) as f:
        rows = json.load(f)
    now = int(time.time())
    added = 0
    for r in rows:
        geo = r.get("geo") or {}
        url = r.get("url") or f"rtsp://{r['ip']}:{r['port']}{r.get('path', '/')}"
        cur = con.execute(
            "INSERT OR IGNORE INTO cams (id, host, port, url, path, kind, label,"
            " state, realm, shot, user, pass, country, region, city, isp, lat,"
            " lon, source, first_seen, last_seen, desc) VALUES (?,?,?,?,?,?,?,?,?,?,"
            "?,?,?,?,?,?,?,?,?,?,?,?)",
            (r["id"], r["ip"], int(r["port"]), url, r.get("path", "/"),
             "rtsp" if not r.get("url") else r.get("kind", "jpeg"),
             r.get("label", ""), r.get("state", "locked"), r.get("realm", ""),
             r.get("shot", ""), r.get("user", ""), r.get("pass", ""),
             geo.get("country", ""), geo.get("regionName", ""),
             geo.get("city", ""), geo.get("isp", ""), geo.get("lat"),
             geo.get("lon"), "targets.json", now, now, r.get("desc", "")))
        added += cur.rowcount
    con.commit()
    return added


def upsert(con, row):
    """Insert a discovered camera, keep existing state and geo."""
    now = int(time.time())
    cur = con.execute(
        "INSERT OR IGNORE INTO cams (id, host, port, url, path, kind, label,"
        " state, source, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (row["id"], row["host"], int(row["port"]), row["url"], row.get("path", "/"),
         row.get("kind", "jpeg"), row.get("label", ""), "new",
         row.get("source", ""), now, now))
    con.commit()
    return cur.rowcount


def get(con, cid):
    return con.execute("SELECT * FROM cams WHERE id=?", (cid,)).fetchone()


def page(con, state=None, q="", limit=24, offset=0, country=""):
    where, args = [], []
    if country:
        where.append("country=?")
        args.append(country)
    if state in ("open", "locked", "new", "unreach", "dead", "dup"):
        where.append("state=?")
        args.append(state)
    else:
        where.append("state IN ('open','locked')")
    if q:
        where.append("(host LIKE ? OR city LIKE ? OR label LIKE ? OR isp LIKE ?)")
        args += [f"%{q}%"] * 4
    sql = ("SELECT * FROM cams WHERE " + " AND ".join(where) +
           " ORDER BY (state='open') DESC, last_seen DESC LIMIT ? OFFSET ?")
    return con.execute(sql, args + [limit, offset]).fetchall()


def count(con, state=None, q="", country=""):
    where, args = [], []
    if country:
        where.append("country=?")
        args.append(country)
    if state in ("open", "locked", "new", "unreach", "dead", "dup"):
        where.append("state=?")
        args.append(state)
    else:
        where.append("state IN ('open','locked')")
    if q:
        where.append("(host LIKE ? OR city LIKE ? OR label LIKE ? OR isp LIKE ?)")
        args += [f"%{q}%"] * 4
    return con.execute("SELECT count(*) FROM cams WHERE " + " AND ".join(where),
                       args).fetchone()[0]


def stats(con):
    rows = con.execute("SELECT state, count(*) c FROM cams GROUP BY state").fetchall()
    return {r["state"]: r["c"] for r in rows}


def due(con, limit=200, every=60, max_fail=5):
    now = int(time.time())
    return con.execute(
        "SELECT * FROM cams WHERE state IN ('new','unreach','locked','open')"
        " AND fail < ? AND (state='new' OR last_seen IS NULL OR last_seen < ?)"
        " ORDER BY tries ASC, last_seen ASC LIMIT ?",
        (max_fail, now - every, limit)).fetchall()


def mark(con, cid, state, note="", fail=None, thumb=None, phash=None):
    sets = ["state=?", "note=?", "last_seen=?", "tries=tries+1"]
    args = [state, note[:300], int(time.time())]
    if fail is not None:
        sets.append("fail=?")
        args.append(fail)
    if phash is not None:
        sets.append("phash=?")
        args.append(phash)
    if thumb:
        sets.append("shot=?")
        args.append("thumbs/" + cid + ".jpg")
        path = thumb_path(cid)
        with open(path, "wb") as f:
            f.write(thumb)
    args.append(cid)
    con.execute(f"UPDATE cams SET {', '.join(sets)} WHERE id=?", args)
    con.commit()


def set_creds(con, cid, user, password):
    con.execute("UPDATE cams SET user=?, pass=?, state='open', fail=0 WHERE id=?",
                (user, password, cid))
    con.commit()


def set_svc(con, cid, svc, banner, shell, caps):
    con.execute("UPDATE cams SET svc=?, svc_banner=?, shell=?, caps=?, last_seen=? "
                "WHERE id=?", (svc[:200], banner[:120], int(shell), caps, int(time.time()), cid))
    con.commit()


def set_stage(con, cid, stage):
    con.execute("UPDATE cams SET stage=? WHERE id=?", (stage, cid))
    con.commit()


def set_geo(con, cid, geo):
    con.execute("UPDATE cams SET country=?, region=?, city=?, isp=?, lat=?, lon=?"
                " WHERE id=?", (geo.get("country", ""), geo.get("regionName", ""),
                                geo.get("city", ""), geo.get("isp", ""),
                                geo.get("lat"), geo.get("lon"), cid))
    con.commit()


if __name__ == "__main__":
    con = connect()
    print("imported", import_seed(con))
    print(stats(con))
