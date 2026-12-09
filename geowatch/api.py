"""FastAPI server: REST API, the automatic background jobs and the dashboard."""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
import hmac

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import jobs, notify, push, store
from .config import ROOT, settings
from .imagery import bbox_area_m2

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    store.init()
    store.fail_interrupted_runs()
    jobs.start_worker()
    sched = BackgroundScheduler()
    jobs.schedule(sched)
    sched.start()
    log.info("GeoWatch running: live hazard feeds every 5 min, area forecasts every 3 h, "
             "new-image checks every 2 h")
    yield
    sched.shutdown(wait=False)


app = FastAPI(title="GeoWatch", version="0.3.0", lifespan=lifespan)

AUTH_COOKIE = "gw_auth"
OPEN_PATHS = {"/api/auth", "/api/login"}


def _authorised(request: Request) -> bool:
    if not settings.access_token:
        return True
    given = request.cookies.get(AUTH_COOKIE) or request.headers.get("x-geowatch-key") or ""
    return hmac.compare_digest(given.encode(), settings.access_token.encode())


@app.middleware("http")
async def require_access_code(request: Request, call_next):
    """When GW_ACCESS_TOKEN is set (needed once phones / the internet can reach the server),
    every API call needs that access code. The app page itself loads and asks for it."""
    path = request.url.path
    if path.startswith(("/api/", "/docs", "/openapi.json")) and path not in OPEN_PATHS             and not _authorised(request):
        return JSONResponse({"detail": "Access code required."}, status_code=401)
    response = await call_next(request)
    if path in ("/", "/index.html", "/sw.js", "/manifest.json"):
        # always revalidate the app itself, so browsers and the Android app pick up updates at once
        response.headers["Cache-Control"] = "no-cache"
    return response


class LoginIn(BaseModel):
    code: str


@app.get("/api/auth")
def auth_state(request: Request):
    return {"required": bool(settings.access_token), "ok": _authorised(request)}


@app.post("/api/login")
def login(body: LoginIn, request: Request, response: Response):
    if not settings.access_token:
        return {"ok": True}
    if not hmac.compare_digest(body.code.strip().encode(), settings.access_token.encode()):
        raise HTTPException(401, "Wrong access code.")
    response.set_cookie(AUTH_COOKIE, settings.access_token, max_age=365 * 86400, httponly=True,
                        samesite="strict", secure=request.url.scheme == "https")
    return {"ok": True}


class AOIIn(BaseModel):
    name: str
    bbox: list[float] = Field(..., min_length=4, max_length=4,
                              description="[min_lon, min_lat, max_lon, max_lat]")
    concessions: dict | None = None
    protected_areas: dict | None = None
    interval_days: int = 7


class AOIPatch(BaseModel):
    name: str | None = None
    concessions: dict | None = None
    protected_areas: dict | None = None
    interval_days: int | None = None
    active: bool | None = None


class RunIn(BaseModel):
    baseline_start: date | None = None
    baseline_end: date | None = None
    current_start: date | None = None
    current_end: date | None = None


class SettingsIn(BaseModel):
    global_min_level: str | None = None
    area_min_level: str | None = None
    webhook_url: str | None = None
    telegram_token: str | None = None
    telegram_chat_id: str | None = None


def _bg(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


# --------------------------------------------------------------------------- status
@app.get("/api/config")
def config():
    return {"max_area_km2": settings.max_area_km2}


@app.get("/api/status")
def status():
    q = jobs.queue_state()
    return {"feeds": jobs.FEED_STATUS, "queue": q}


# --------------------------------------------------------------------------- areas
def _with_state(a: dict) -> dict:
    q = jobs.queue_state()
    return a | {"running": q["running"] == a["id"], "queued": a["id"] in q["queued"]}


@app.get("/api/aois")
def aois():
    return [_with_state(a) for a in store.list_aois()]


@app.get("/api/aois/{aoi_id}")
def aoi(aoi_id: int):
    a = store.get_aoi(aoi_id)
    if not a:
        raise HTTPException(404, "Area not found")
    return _with_state(a)


@app.post("/api/aois")
def create_aoi(body: AOIIn, run_now: bool = True):
    minx, miny, maxx, maxy = body.bbox
    if not (minx < maxx and miny < maxy):
        raise HTTPException(400, "bbox must be [min_lon, min_lat, max_lon, max_lat]")
    km2 = bbox_area_m2(tuple(body.bbox)) / 1e6
    if km2 > settings.max_area_km2:
        raise HTTPException(400, f"This area is {km2:,.0f} km². The limit is "
                                 f"{settings.max_area_km2:,.0f} km² (about 50 x 50 km). Zoom in "
                                 "and draw a smaller rectangle, or split it into several areas.")
    a = store.create_aoi(body.name, body.bbox, body.concessions, body.protected_areas,
                         body.interval_days)
    _bg(jobs.area_forecasts, a["id"])  # river, weather and nearby hazards right away
    if run_now:
        jobs.enqueue(a["id"], reason="(new area)")
    return _with_state(a)


@app.post("/api/demo")
def demo():
    """One-click demo: La Pampa gold-mining zone, Madre de Dios (Peru), 2016 vs 2019."""
    a = store.create_aoi("Demo - La Pampa gold mining, Peru", [-70.05, -12.98, -69.95, -12.90],
                         interval_days=30)
    _bg(jobs.area_forecasts, a["id"])
    jobs.enqueue(a["id"], (date(2016, 6, 1), date(2016, 9, 30)),
                 (date(2019, 6, 1), date(2019, 9, 30)), reason="(demo)")
    return _with_state(a)


@app.patch("/api/aois/{aoi_id}")
def patch_aoi(aoi_id: int, body: AOIPatch):
    return store.update_aoi(aoi_id, **body.model_dump(exclude_none=True))


@app.delete("/api/aois/{aoi_id}")
def delete_aoi(aoi_id: int):
    if jobs.queue_state()["running"] == aoi_id:
        raise HTTPException(409, "This area is being checked right now. Try again in a few minutes.")
    store.delete_aoi(aoi_id)
    with store.db() as con:
        con.execute("DELETE FROM events WHERE aoi_id=?", (aoi_id,))
    return {"ok": True}


@app.post("/api/aois/{aoi_id}/run")
def run(aoi_id: int, body: RunIn | None = None):
    if not store.get_aoi(aoi_id):
        raise HTTPException(404, "Area not found")
    base = cur = None
    if body and all([body.baseline_start, body.baseline_end, body.current_start, body.current_end]):
        base = (body.baseline_start, body.baseline_end)
        cur = (body.current_start, body.current_end)
    queued = jobs.enqueue(aoi_id, base, cur, reason="(manual)")
    _bg(jobs.area_forecasts, aoi_id)
    return {"queued": queued}


# --------------------------------------------------------------------------- runs
@app.get("/api/runs")
def runs(aoi_id: int | None = None):
    return [{k: v for k, v in r.items() if k != "report_md"} for r in store.list_runs(aoi_id)]


@app.get("/api/runs/{run_id}")
def run_detail(run_id: int):
    r = store.get_run(run_id)
    if not r:
        raise HTTPException(404)
    return r


@app.get("/api/runs/{run_id}/report", response_class=PlainTextResponse)
def run_report(run_id: int):
    r = store.get_run(run_id)
    if not r or not r["report_md"]:
        raise HTTPException(404, "No report for this run")
    return r["report_md"]


@app.get("/api/runs/{run_id}/files/{name}")
def run_file(run_id: int, name: str):
    if name not in {"before.png", "after.png", "change.png", "findings.geojson", "report.md"}:
        raise HTTPException(404)
    r = store.get_run(run_id)
    if not r or not r["output_dir"]:
        raise HTTPException(404)
    p = Path(r["output_dir"]) / name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


# --------------------------------------------------------------------------- satellite findings
@app.get("/api/alerts")
def alerts(aoi_id: int | None = None, run_id: int | None = None, min_severity: str | None = None):
    return store.list_alerts(aoi_id, run_id, min_severity)


@app.get("/api/alerts.geojson")
def alerts_geojson(aoi_id: int | None = None, run_id: int | None = None,
                   min_severity: str | None = None):
    feats = [{"type": "Feature", "geometry": a["geometry"],
              "properties": {k: v for k, v in a.items() if k != "geometry"}}
             for a in store.list_alerts(aoi_id, run_id, min_severity)]
    return {"type": "FeatureCollection", "features": feats}


@app.post("/api/alerts/{alert_id}/status")
def alert_status(alert_id: int, status: str):
    if status not in ("new", "confirmed", "dismissed"):
        raise HTTPException(400, "status must be new, confirmed or dismissed")
    store.set_alert_status(alert_id, status)
    return {"ok": True}


# --------------------------------------------------------------------------- live events
@app.get("/api/events")
def events(scope: str = "all", aoi_id: int | None = None, kinds: str | None = None,
           min_level: str = "green", hours: int = 72, limit: int = 500):
    return store.list_events(aoi_id, scope, kinds.split(",") if kinds else None, min_level,
                             hours, limit)


@app.get("/api/events/unread")
def events_unread():
    prefs = store.get_settings()
    ev = store.list_events(active_hours=72, unread_only=True, limit=2000)
    shown = [e for e in ev if notify.should_notify(e, prefs)]
    return {"count": len(shown), "latest_id": max((e["id"] for e in shown), default=0),
            "items": shown[:20]}


@app.post("/api/events/read")
def events_read(ids: list[int] | None = None):
    store.mark_events_read(ids)
    return {"ok": True}


@app.post("/api/feeds/refresh")
def feeds_refresh():
    _bg(jobs.poll_feeds)
    return {"ok": True}


# --------------------------------------------------------------------------- settings
@app.get("/api/settings")
def get_settings():
    s = store.get_settings()
    return s | {"telegram_token": "••••" + s["telegram_token"][-4:] if s["telegram_token"] else ""}


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    vals = body.model_dump(exclude_none=True)
    if vals.get("telegram_token", "").startswith("••••"):
        vals.pop("telegram_token")  # unchanged masked value
    for k in ("global_min_level", "area_min_level"):
        if k in vals and vals[k] not in ("off", *store.LEVELS):
            raise HTTPException(400, f"{k} must be off, green, yellow, orange or red")
    store.save_settings(vals)
    return get_settings()


@app.post("/api/settings/test")
def test_notification():
    res = notify.send("✅ GeoWatch test alert: notifications are working.")
    if store.list_push_subs():
        res["push"] = push.send({"title": "✅ GeoWatch test alert", "tag": "gw-test",
                                 "body": "Phone notifications are working.", "url": "/?view=settings"})
    if not res:
        raise HTTPException(400, "No notification channel is set up yet.")
    return res



# --------------------------------------------------------------------------- phone push
class PushSubIn(BaseModel):
    endpoint: str
    keys: dict[str, str]
    device: str = ""


@app.get("/api/push/key")
def push_key():
    return {"key": push.public_key(), "devices": len(store.list_push_subs())}


@app.post("/api/push/subscribe")
def push_subscribe(body: PushSubIn):
    if not body.endpoint.startswith("https://") or not {"p256dh", "auth"} <= body.keys.keys():
        raise HTTPException(400, "Not a valid push subscription.")
    store.add_push_sub(body.endpoint, body.keys["p256dh"], body.keys["auth"], body.device)
    return {"ok": True, "devices": len(store.list_push_subs())}


@app.post("/api/push/unsubscribe")
def push_unsubscribe(body: PushSubIn):
    store.remove_push_sub(body.endpoint)
    return {"ok": True, "devices": len(store.list_push_subs())}


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
