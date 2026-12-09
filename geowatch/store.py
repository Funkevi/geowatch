"""SQLite persistence for watched areas, monitoring runs and alerts."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS aois (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  bbox TEXT NOT NULL,                 -- [minlon, minlat, maxlon, maxlat]
  concessions TEXT,                   -- GeoJSON FeatureCollection of licensed mining areas
  protected_areas TEXT,               -- GeoJSON FeatureCollection of protected areas
  interval_days INTEGER NOT NULL DEFAULT 7,
  active INTEGER NOT NULL DEFAULT 1,
  last_run_at TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  aoi_id INTEGER NOT NULL REFERENCES aois(id) ON DELETE CASCADE,
  status TEXT NOT NULL,               -- running | done | failed
  baseline TEXT, current TEXT,
  stats TEXT, report_md TEXT, report_by TEXT, error TEXT,
  output_dir TEXT,
  started_at TEXT NOT NULL, finished_at TEXT
);
CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  aoi_id INTEGER NOT NULL REFERENCES aois(id) ON DELETE CASCADE,
  type TEXT NOT NULL, severity TEXT NOT NULL,
  area_ha REAL, confidence REAL, lat REAL, lon REAL,
  legal_status TEXT, in_protected_area INTEGER,
  metrics TEXT, geometry TEXT,
  status TEXT NOT NULL DEFAULT 'new', -- new | confirmed | dismissed
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alerts_aoi ON alerts(aoi_id, created_at);
-- one live feed of everything worth knowing: global hazards, area forecasts, satellite findings
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL, source_id TEXT NOT NULL,
  aoi_id INTEGER NOT NULL DEFAULT 0,          -- 0 = global event, else the watched area it concerns
  kind TEXT NOT NULL, title TEXT NOT NULL, level TEXT NOT NULL,
  lat REAL, lon REAL, url TEXT, details TEXT, track TEXT,
  started TEXT, updated TEXT,
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
  read INTEGER NOT NULL DEFAULT 0, notified INTEGER NOT NULL DEFAULT 0,
  UNIQUE(source, source_id, aoi_id)
);
CREATE INDEX IF NOT EXISTS idx_events_seen ON events(last_seen);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS push_subs (
  endpoint TEXT PRIMARY KEY, p256dh TEXT NOT NULL, auth TEXT NOT NULL,
  device TEXT, created_at TEXT
);
"""

JSON_COLS = {"bbox", "concessions", "protected_areas", "baseline", "current", "stats",
             "metrics", "geometry", "conditions", "track"}
LEVELS = ["green", "yellow", "orange", "red"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def db():
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(settings.db_path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")  # feeds, scheduler and API write concurrently
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with db() as con:
        con.executescript(SCHEMA)
        cols = {r[1] for r in con.execute("PRAGMA table_info(runs)")}
        if "progress" not in cols:
            con.execute("ALTER TABLE runs ADD COLUMN progress TEXT")
        cols = {r[1] for r in con.execute("PRAGMA table_info(aois)")}
        for col in ("conditions", "last_image_check"):
            if col not in cols:
                con.execute(f"ALTER TABLE aois ADD COLUMN {col} TEXT")


def fail_interrupted_runs():
    """Runs left 'running' by a server that stopped can never finish: mark them failed."""
    with db() as con:
        con.execute("UPDATE runs SET status='failed', error='Interrupted: the server stopped "
                    "before this run finished. Click Run now to retry.', finished_at=? "
                    "WHERE status='running'", (now(),))


def set_progress(run_id, msg):
    with db() as con:
        con.execute("UPDATE runs SET progress=? WHERE id=?", (msg, run_id))


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k in JSON_COLS & d.keys():
        if d[k]:
            d[k] = json.loads(d[k])
    return d


def _dump(v):
    return json.dumps(v) if v is not None else None


# ---- AOIs
def create_aoi(name, bbox, concessions=None, protected_areas=None, interval_days=7) -> dict:
    with db() as con:
        cur = con.execute(
            "INSERT INTO aois(name,bbox,concessions,protected_areas,interval_days,created_at)"
            " VALUES (?,?,?,?,?,?)",
            (name, _dump(list(bbox)), _dump(concessions), _dump(protected_areas),
             interval_days, now()))
        return get_aoi(cur.lastrowid, con)


def get_aoi(aoi_id, con=None):
    if con is None:
        with db() as c:
            return _row(c.execute("SELECT * FROM aois WHERE id=?", (aoi_id,)).fetchone())
    return _row(con.execute("SELECT * FROM aois WHERE id=?", (aoi_id,)).fetchone())


def list_aois():
    with db() as con:
        return [_row(r) for r in con.execute("SELECT * FROM aois ORDER BY id")]


def update_aoi(aoi_id, **fields):
    allowed = {"name", "bbox", "concessions", "protected_areas", "interval_days", "active",
               "conditions", "last_image_check"}
    sets = {k: (_dump(v) if k in JSON_COLS else v) for k, v in fields.items() if k in allowed}
    if not sets:
        return get_aoi(aoi_id)
    with db() as con:
        con.execute(f"UPDATE aois SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?",
                    (*sets.values(), aoi_id))
    return get_aoi(aoi_id)


def delete_aoi(aoi_id):
    with db() as con:
        con.execute("DELETE FROM aois WHERE id=?", (aoi_id,))


def due_aois() -> list[dict]:
    out = []
    for a in list_aois():
        if not a["active"]:
            continue
        if not a["last_run_at"]:
            out.append(a)
            continue
        age = datetime.now(timezone.utc) - datetime.fromisoformat(a["last_run_at"])
        if age.total_seconds() >= a["interval_days"] * 86400:
            out.append(a)
    return out


# ---- runs
def start_run(aoi_id, baseline, current) -> int:
    with db() as con:
        cur = con.execute(
            "INSERT INTO runs(aoi_id,status,baseline,current,started_at) VALUES (?,?,?,?,?)",
            (aoi_id, "running", _dump(baseline), _dump(current), now()))
        con.execute("UPDATE aois SET last_run_at=? WHERE id=?", (now(), aoi_id))
        return cur.lastrowid


def finish_run(run_id, status, stats=None, report_md=None, report_by=None, error=None,
               output_dir=None):
    with db() as con:
        con.execute(
            "UPDATE runs SET status=?, stats=?, report_md=?, report_by=?, error=?, output_dir=?,"
            " finished_at=? WHERE id=?",
            (status, _dump(stats), report_md, report_by, error, output_dir, now(), run_id))


def get_run(run_id):
    with db() as con:
        return _row(con.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())


def list_runs(aoi_id=None, limit=50):
    q, args = "SELECT * FROM runs", []
    if aoi_id:
        q, args = q + " WHERE aoi_id=?", [aoi_id]
    with db() as con:
        rows = con.execute(q + " ORDER BY id DESC LIMIT ?", (*args, limit))
        return [_row(r) for r in rows]


# ---- alerts
def save_alerts(run_id, aoi_id, findings):
    with db() as con:
        con.executemany(
            "INSERT INTO alerts(run_id,aoi_id,type,severity,area_ha,confidence,lat,lon,"
            "legal_status,in_protected_area,metrics,geometry,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(run_id, aoi_id, f["type"], f["severity"], f["area_ha"], f["confidence"], f["lat"],
              f["lon"], f["legal_status"], int(f["in_protected_area"]), _dump(f["metrics"]),
              _dump(f["geometry"]), now()) for f in findings])


def list_alerts(aoi_id=None, run_id=None, min_severity=None, limit=1000):
    order = ["critical", "high", "medium", "low", "info"]
    q, args = "SELECT * FROM alerts WHERE 1=1", []
    if aoi_id:
        q += " AND aoi_id=?"; args.append(aoi_id)
    if run_id:
        q += " AND run_id=?"; args.append(run_id)
    if min_severity in order:
        sev = order[: order.index(min_severity) + 1]
        q += f" AND severity IN ({','.join('?' * len(sev))})"; args += sev
    with db() as con:
        rank = " ".join(f"WHEN '{s}' THEN {i}" for i, s in enumerate(order))
        rows = con.execute(q + f" ORDER BY run_id DESC, CASE severity {rank} END, area_ha DESC"
                           " LIMIT ?", (*args, limit))
        return [_row(r) for r in rows]


def set_alert_status(alert_id, status):
    with db() as con:
        con.execute("UPDATE alerts SET status=? WHERE id=?", (status, alert_id))


# ---- live events (global hazards, area forecasts, satellite findings)
def upsert_events(events: list[dict]) -> list[dict]:
    """Insert or refresh events. Returns the ones that are new or got more severe."""
    fresh = []
    ts = now()
    with db() as con:
        for e in events:
            aoi_id = e.get("aoi_id") or 0
            row = con.execute("SELECT id, level FROM events WHERE source=? AND source_id=? AND aoi_id=?",
                              (e["source"], str(e["source_id"]), aoi_id)).fetchone()
            vals = (e["kind"], e["title"][:300], e["level"], e.get("lat"), e.get("lon"), e.get("url"),
                    (e.get("details") or "")[:1000], _dump(e.get("track")), e.get("started"),
                    e.get("updated"))
            if row is None:
                cur = con.execute(
                    "INSERT INTO events(kind,title,level,lat,lon,url,details,track,started,updated,"
                    "source,source_id,aoi_id,first_seen,last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (*vals, e["source"], str(e["source_id"]), aoi_id, ts, ts))
                fresh.append(e | {"id": cur.lastrowid, "aoi_id": aoi_id})
            else:
                escalated = LEVELS.index(e["level"]) > LEVELS.index(row["level"])
                con.execute(
                    "UPDATE events SET kind=?,title=?,level=?,lat=?,lon=?,url=?,details=?,track=?,"
                    "started=?,updated=?,last_seen=?" + (",read=0,notified=0" if escalated else "")
                    + " WHERE id=?", (*vals, ts, row["id"]))
                if escalated:
                    fresh.append(e | {"id": row["id"], "aoi_id": aoi_id, "escalated": True})
    return fresh


def list_events(aoi_id=None, scope="all", kinds=None, min_level="green", active_hours=72,
                limit=500, unread_only=False):
    q = ("SELECT e.*, a.name AS aoi_name FROM events e LEFT JOIN aois a ON a.id = e.aoi_id "
         "WHERE e.last_seen >= ?")
    since = datetime.now(timezone.utc).timestamp() - active_hours * 3600
    args: list = [datetime.fromtimestamp(since, timezone.utc).isoformat(timespec="seconds")]
    if aoi_id:
        q += " AND e.aoi_id=?"; args.append(aoi_id)
    elif scope == "areas":
        q += " AND e.aoi_id>0"
    elif scope == "global":
        q += " AND e.aoi_id=0"
    if kinds:
        q += f" AND e.kind IN ({','.join('?' * len(kinds))})"; args += list(kinds)
    lv = LEVELS[LEVELS.index(min_level):] if min_level in LEVELS else LEVELS
    q += f" AND e.level IN ({','.join('?' * len(lv))})"; args += lv
    if unread_only:
        q += " AND e.read=0"
    rank = " ".join(f"WHEN '{l}' THEN {i}" for i, l in enumerate(reversed(LEVELS)))
    q += f" ORDER BY (e.aoi_id>0) DESC, CASE e.level {rank} END, e.first_seen DESC LIMIT ?"
    with db() as con:
        return [_row(r) for r in con.execute(q, (*args, limit))]


def mark_events_read(ids=None):
    with db() as con:
        if ids:
            con.executemany("UPDATE events SET read=1 WHERE id=?", [(i,) for i in ids])
        else:
            con.execute("UPDATE events SET read=1")


def mark_notified(ids):
    with db() as con:
        con.executemany("UPDATE events SET notified=1 WHERE id=?", [(i,) for i in ids])


def add_push_sub(endpoint: str, p256dh: str, auth: str, device: str = ""):
    with db() as con:
        con.execute("INSERT INTO push_subs(endpoint,p256dh,auth,device,created_at) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(endpoint) DO UPDATE SET p256dh=excluded.p256dh, auth=excluded.auth, "
                    "device=excluded.device", (endpoint, p256dh, auth, device[:120], now()))


def remove_push_sub(endpoint: str):
    with db() as con:
        con.execute("DELETE FROM push_subs WHERE endpoint=?", (endpoint,))


def list_push_subs() -> list[dict]:
    with db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM push_subs ORDER BY created_at")]


def prune_events(days=14):
    cutoff = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - days * 86400,
                                    timezone.utc).isoformat(timespec="seconds")
    with db() as con:
        con.execute("DELETE FROM events WHERE last_seen < ?", (cutoff,))


# ---- user settings (notification channels etc.)
DEFAULT_SETTINGS = {
    "global_min_level": "red",      # notify about worldwide events at or above this level
    "area_min_level": "yellow",     # notify about events concerning my areas at or above this
    "webhook_url": "",              # Slack / Teams / Discord / Google Chat incoming webhook
    "telegram_token": "", "telegram_chat_id": "",
}


def get_settings() -> dict:
    with db() as con:
        rows = {r["key"]: json.loads(r["value"]) for r in con.execute("SELECT * FROM settings")}
    return DEFAULT_SETTINGS | rows


def save_settings(values: dict) -> dict:
    with db() as con:
        for k, v in values.items():
            if k in DEFAULT_SETTINGS:
                con.execute("INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO "
                            "UPDATE SET value=excluded.value", (k, json.dumps(v)))
    return get_settings()
