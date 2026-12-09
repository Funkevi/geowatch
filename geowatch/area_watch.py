"""Real-time checks for each watched area (no satellite download needed).

* River overflow  - GloFAS river-discharge forecast (Open-Meteo Flood API) for the biggest
                    river in the area, compared with that river's own 20-year history.
* Extreme weather - 7-day forecast of rainfall and wind gusts (Open-Meteo).
* Nearby hazards  - live global events (cyclones, floods, quakes, fires, volcanoes) close to the area.
* New imagery     - asks the Sentinel-2 catalogue whether a new clear image of the area exists,
                    so the satellite analysis runs as soon as fresh data arrives.
"""

from __future__ import annotations

import logging
import math
from datetime import date, datetime, timedelta, timezone

import requests

from . import store

log = logging.getLogger(__name__)
UA = {"User-Agent": "GeoWatch/0.2 (environmental monitoring)"}

# how close a global event must be to matter for an area (km from the area's edge)
NEAR_KM = {"cyclone": 500, "storm": 300, "flood": 150, "earthquake": 200, "volcano": 100,
           "wildfire": 30, "drought": 300, "landslide": 50}


def _center(bbox):
    return (bbox[1] + bbox[3]) / 2, (bbox[0] + bbox[2]) / 2


def haversine_km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def distance_to_area_km(bbox, lat, lon):
    """Distance from a point to the nearest edge of the bbox (0 if inside)."""
    clat = min(max(lat, bbox[1]), bbox[3])
    clon = min(max(lon, bbox[0]), bbox[2])
    return haversine_km(lat, lon, clat, clon)


# --------------------------------------------------------------------------- river overflow

def _river_reference(aoi) -> dict | None:
    """Find the largest river in the area and its flood thresholds (cached on the area)."""
    cond = aoi.get("conditions") or {}
    if cond.get("river_ref"):
        return cond["river_ref"]
    x1, y1, x2, y2 = aoi["bbox"]
    pts = [(y1 + (y2 - y1) * (i + .5) / 3, x1 + (x2 - x1) * (j + .5) / 3)
           for i in range(3) for j in range(3)]
    end = date.today() - timedelta(days=60)
    r = requests.get("https://flood-api.open-meteo.com/v1/flood", headers=UA, timeout=90, params={
        "latitude": ",".join(f"{p[0]:.4f}" for p in pts),
        "longitude": ",".join(f"{p[1]:.4f}" for p in pts),
        "daily": "river_discharge", "start_date": (end - timedelta(days=365 * 20)).isoformat(),
        "end_date": end.isoformat()})
    r.raise_for_status()
    data = r.json()
    data = data if isinstance(data, list) else [data]
    best = None
    for d in data:
        q = sorted(v for v in d["daily"]["river_discharge"] if v is not None)
        if len(q) < 3000:
            continue
        mean = sum(q) / len(q)
        if best is None or mean > best["mean"]:
            best = {"lat": d["latitude"], "lon": d["longitude"], "mean": round(mean, 2),
                    "p90": q[int(len(q) * .90)], "p95": q[int(len(q) * .95)],
                    "p99": q[int(len(q) * .99)], "max": q[-1]}
    if best is None or best["mean"] < 1:  # no real river here
        best = {"none": True}
    return best


def check_river(aoi) -> tuple[dict, dict | None]:
    ref = _river_reference(aoi)
    if ref.get("none"):
        return {"ref": ref, "status": "no_river"}, None
    r = requests.get("https://flood-api.open-meteo.com/v1/flood", headers=UA, timeout=60, params={
        "latitude": ref["lat"], "longitude": ref["lon"],
        "daily": "river_discharge,river_discharge_max", "forecast_days": 10, "past_days": 1})
    r.raise_for_status()
    d = r.json()["daily"]
    rows = [(t, q or 0, qm or q or 0) for t, q, qm in
            zip(d["time"], d["river_discharge"], d.get("river_discharge_max") or d["river_discharge"])]
    peak_day, peak, peak_hi = max(rows, key=lambda x: x[1])
    pct = peak / ref["p99"] * 100 if ref["p99"] else 0
    level = ("red" if peak >= ref["p99"] else "orange" if peak >= ref["p95"]
             else "yellow" if peak >= ref["p90"] else None)
    status = {"ref": ref, "status": level or "normal", "peak": round(peak, 1),
              "peak_day": peak_day, "peak_upper": round(peak_hi, 1),
              "pct_of_flood": round(pct), "series": [[t, round(q, 1)] for t, q, _ in rows]}
    event = None
    if level:
        words = {"red": "Severe river flooding likely", "orange": "River overflow possible",
                 "yellow": "River unusually high"}[level]
        event = {"source": "Forecast", "source_id": f"river-{aoi['id']}-{peak_day}",
                 "kind": "river_flood", "title": f"{words}: {aoi['name']}", "level": level,
                 "lat": ref["lat"], "lon": ref["lon"],
                 "url": f"https://www.google.com/maps/@{ref['lat']},{ref['lon']},11z",
                 "details": f"River flow forecast to peak at {peak:,.0f} m³/s on {peak_day} "
                            f"({pct:.0f}% of its 1-in-100-days level of {ref['p99']:,.0f} m³/s).",
                 "started": peak_day, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return status, event


# --------------------------------------------------------------------------- weather

def check_weather(aoi) -> tuple[dict, list[dict]]:
    lat, lon = _center(aoi["bbox"])
    r = requests.get("https://api.open-meteo.com/v1/forecast", headers=UA, timeout=45, params={
        "latitude": lat, "longitude": lon, "forecast_days": 7, "timezone": "UTC",
        "daily": "precipitation_sum,wind_gusts_10m_max,temperature_2m_max"})
    r.raise_for_status()
    d = r.json()["daily"]
    days = list(zip(d["time"], d["precipitation_sum"], d["wind_gusts_10m_max"], d["temperature_2m_max"]))
    rain_day, rain = max(((t, p or 0) for t, p, _, _ in days), key=lambda x: x[1])
    gust_day, gust = max(((t, g or 0) for t, _, g, _ in days), key=lambda x: x[1])
    events = []
    rl = "red" if rain >= 150 else "orange" if rain >= 100 else "yellow" if rain >= 60 else None
    if rl:
        events.append({"kind": "heavy_rain", "level": rl, "day": rain_day,
                       "title": f"Extreme rainfall forecast: {aoi['name']}",
                       "details": f"{rain:.0f} mm of rain expected on {rain_day}. Flash floods "
                                  "and river overflow are possible."})
    wl = "red" if gust >= 150 else "orange" if gust >= 118 else "yellow" if gust >= 90 else None
    if wl:
        events.append({"kind": "windstorm", "level": wl, "day": gust_day,
                       "title": ("Hurricane-force winds" if gust >= 118 else "Damaging winds")
                                + f" forecast: {aoi['name']}",
                       "details": f"Wind gusts up to {gust:.0f} km/h expected on {gust_day}."})
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    full = [{"source": "Forecast", "source_id": f"{e['kind']}-{aoi['id']}-{e['day']}",
             "kind": e["kind"], "title": e["title"], "level": e["level"], "lat": lat, "lon": lon,
             "url": f"https://open-meteo.com/en/docs#latitude={lat:.3f}&longitude={lon:.3f}",
             "details": e["details"], "started": e["day"], "updated": now} for e in events]
    status = {"max_rain_mm": round(rain, 1), "max_rain_day": rain_day,
              "max_gust_kmh": round(gust), "max_gust_day": gust_day,
              "days": [{"day": t, "rain": p, "gust": g, "tmax": tx} for t, p, g, tx in days]}
    return status, full


# --------------------------------------------------------------------------- nearby hazards

def nearby_events(aoi, global_events: list[dict]) -> list[dict]:
    out = []
    for e in global_events:
        limit = NEAR_KM.get(e["kind"])
        if limit is None or e.get("lat") is None:
            continue
        km = distance_to_area_km(aoi["bbox"], e["lat"], e["lon"])
        if km > limit:
            continue
        where = "inside" if km < 1 else f"{km:,.0f} km from"
        out.append(e | {"source": e["source"], "source_id": f"near-{e['source']}-{e['source_id']}",
                        "title": f"{e['title']} ({where} {aoi['name']})",
                        "details": (e.get("details") or "") + f" Distance to your area: {km:,.0f} km."})
    return out


# --------------------------------------------------------------------------- new imagery

def new_clear_image(aoi, max_cloud=40) -> str | None:
    """Return the id of a Sentinel-2 scene newer than the last check, if one exists."""
    from .imagery import search_items

    last = aoi.get("last_run_at")
    if not last:
        return None
    since = datetime.fromisoformat(last).date() - timedelta(days=1)
    items = search_items(tuple(aoi["bbox"]), since, date.today() + timedelta(days=1), max_cloud)
    newer = [i for i in items if i.datetime and i.datetime.isoformat() > last]
    return newer[0].id if newer else None


# --------------------------------------------------------------------------- one pass

def check_area(aoi, global_events, with_forecasts=True) -> list[dict]:
    """Update the area's live conditions; return alert events for it."""
    cond = aoi.get("conditions") or {}
    nearby = nearby_events(aoi, global_events)
    events = list(nearby)
    if with_forecasts:
        try:
            river, ev = check_river(aoi)
            cond["river_ref"] = river["ref"]
            cond["river"] = river
            if ev:
                events.append(ev)
        except Exception as exc:
            log.warning("River check failed for %s: %s", aoi["name"], exc)
            cond.setdefault("errors", {})["river"] = str(exc)[:200]
        try:
            weather, evs = check_weather(aoi)
            cond["weather"] = weather
            events += evs
        except Exception as exc:
            log.warning("Weather check failed for %s: %s", aoi["name"], exc)
            cond.setdefault("errors", {})["weather"] = str(exc)[:200]
        cond["forecast_checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cond["nearby"] = [{k: e.get(k) for k in ("kind", "title", "level", "url")} for e in nearby][:20]
    store.update_aoi(aoi["id"], conditions=cond)
    return [e | {"aoi_id": aoi["id"]} for e in events]
