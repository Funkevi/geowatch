"""Everything that runs by itself: live feed polling, area forecasts, new-image triggers,
and a one-at-a-time queue for the heavy satellite analyses.

Schedule (started by the API server):
  every  5 min  global hazard feeds (GDACS, USGS, NASA, NOAA) + hazards near each area
  every  3 h    river-flood and extreme-weather forecasts for each area
  every  2 h    look for a new clear Sentinel-2 image of each area -> analyse it immediately
  every  1 h    safety net: analyse any area not checked within its maximum interval
"""

from __future__ import annotations

import logging
import queue
import threading
from datetime import datetime, timedelta, timezone

from . import area_watch, feeds, monitor, notify, store

log = logging.getLogger(__name__)

FEED_STATUS: dict = {}
_q: "queue.Queue[tuple]" = queue.Queue()
_queued: set[int] = set()
_running: dict = {"aoi_id": None}
_lock = threading.Lock()
SEV_LEVEL = {"critical": "red", "high": "orange", "medium": "yellow", "low": "green"}


# --------------------------------------------------------------------------- satellite queue

def enqueue(aoi_id: int, baseline=None, current=None, reason="") -> bool:
    with _lock:
        if aoi_id in _queued or _running["aoi_id"] == aoi_id:
            return False
        _queued.add(aoi_id)
    log.info("Queued satellite check for area %s %s", aoi_id, reason)
    _q.put((aoi_id, baseline, current))
    return True


def queue_state() -> dict:
    with _lock:
        return {"queued": sorted(_queued), "running": _running["aoi_id"]}


def _worker():
    while True:
        aoi_id, baseline, current = _q.get()
        with _lock:
            _queued.discard(aoi_id)
            _running["aoi_id"] = aoi_id
        try:
            if store.get_aoi(aoi_id):
                run = monitor.run_aoi(aoi_id, baseline, current)
                if run and run["status"] == "done":
                    fresh = store.upsert_events(satellite_events(store.get_aoi(aoi_id), run))
                    notify.deliver(fresh)
        except Exception:
            log.exception("Satellite check for area %s crashed", aoi_id)
        finally:
            with _lock:
                _running["aoi_id"] = None
            _q.task_done()


def start_worker():
    threading.Thread(target=_worker, name="geowatch-satellite", daemon=True).start()


def satellite_events(aoi: dict, run: dict) -> list[dict]:
    """Summarise a finished satellite analysis into alert events (one per change type)."""
    alerts = [a for a in store.list_alerts(run_id=run["id"]) if a["severity"] in SEV_LEVEL
              and a["severity"] != "low"]
    out = []
    for kind in ("mining", "deforestation", "flooding", "burn_scar", "degradation"):
        group = [a for a in alerts if a["type"] == kind]
        if not group:
            continue
        top = max(group, key=lambda a: ("low", "medium", "high", "critical").index(a["severity"]))
        level = SEV_LEVEL[top["severity"]]
        area = sum(a["area_ha"] for a in group)
        illegal = sum(1 for a in group if a["legal_status"] == "unlicensed")
        prot = sum(1 for a in group if a["in_protected_area"])
        title = {
            "mining": (f"{illegal} possible illegal mining site{'s' * (illegal != 1)}" if illegal
                       else f"New mining activity ({len(group)} site{'s' * (len(group) != 1)})"),
            "deforestation": f"Forest cleared ({len(group)} patch{'es' * (len(group) != 1)})",
            "flooding": "Flooding seen on satellite",
            "burn_scar": "Burned land detected",
            "degradation": "Forest thinning detected",
        }[kind] + f": {area:,.0f} ha in {aoi['name']}"
        details = f"Satellite comparison {run['baseline'][0]}–{run['baseline'][1]} vs " \
                  f"{run['current'][0]}–{run['current'][1]}."
        if prot:
            details += f" {prot} site(s) inside a protected area."
        out.append({"source": "Satellite", "source_id": f"run{run['id']}-{kind}", "aoi_id": aoi["id"],
                    "kind": kind, "title": title, "level": level, "lat": top["lat"], "lon": top["lon"],
                    "url": None, "details": details, "started": run["current"][1],
                    "updated": run["finished_at"]})
    return out


# --------------------------------------------------------------------------- scheduled jobs

def poll_feeds():
    events, status = feeds.poll_all()
    FEED_STATUS.update(status)
    fresh = store.upsert_events(events)
    for aoi in store.list_aois():
        if aoi["active"]:
            fresh += store.upsert_events(area_watch.check_area(aoi, events, with_forecasts=False))
    notify.deliver(fresh)
    store.prune_events()
    log.info("Feeds polled: %d events (%d new)", len(events), len(fresh))


def area_forecasts(aoi_id: int | None = None):
    glob = store.list_events(scope="global", active_hours=1)
    aois = [store.get_aoi(aoi_id)] if aoi_id else [a for a in store.list_aois() if a["active"]]
    fresh = []
    for aoi in aois:
        if aoi:
            fresh += store.upsert_events(area_watch.check_area(aoi, glob, with_forecasts=True))
    notify.deliver(fresh)


def imagery_watch():
    """Run the satellite analysis as soon as a new clear image of an area is published."""
    now = datetime.now(timezone.utc)
    for aoi in store.list_aois():
        if not aoi["active"] or not aoi["last_run_at"]:
            continue
        if now - datetime.fromisoformat(aoi["last_run_at"]) < timedelta(days=2):
            continue  # Sentinel-2 revisits every ~5 days; don't re-analyse the same image
        try:
            scene = area_watch.new_clear_image(aoi)
            store.update_aoi(aoi["id"], last_image_check=now.isoformat(timespec="seconds"))
            if scene:
                enqueue(aoi["id"], reason=f"(new image {scene})")
        except Exception as exc:
            log.warning("Image check failed for %s: %s", aoi["name"], exc)


def interval_safety_net():
    for aoi in store.due_aois():
        enqueue(aoi["id"], reason="(interval)")


def schedule(sched):
    now = datetime.now()
    sched.add_job(poll_feeds, "interval", minutes=5, id="feeds", next_run_time=now,
                  max_instances=1, coalesce=True)
    sched.add_job(area_forecasts, "interval", hours=3, id="forecasts",
                  next_run_time=now + timedelta(seconds=60), max_instances=1, coalesce=True)
    sched.add_job(imagery_watch, "interval", hours=2, id="imagery",
                  next_run_time=now + timedelta(minutes=3), max_instances=1, coalesce=True)
    sched.add_job(interval_safety_net, "interval", hours=1, id="interval",
                  next_run_time=now + timedelta(seconds=20), max_instances=1, coalesce=True)
