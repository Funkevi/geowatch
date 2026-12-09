"""Real-time global hazard feeds, normalised into one event format.

Sources (all free, no account):
  GDACS  (UN/EU)   cyclones, floods, earthquakes, volcanoes, wildfires, droughts - with alert levels
  USGS             earthquakes M4.5+ worldwide, updated every minute
  NASA EONET       severe storms, wildfires, volcanoes, floods as they are observed
  NOAA NHC         active Atlantic / East-Pacific hurricanes and tropical storms

Every event: {source, source_id, kind, title, level, lat, lon, url, details, started, updated}
level is one of: red (severe), orange (serious), yellow (watch), green (minor).
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone

import requests

log = logging.getLogger(__name__)
UA = {"User-Agent": "GeoWatch/0.2 (environmental monitoring)"}
LEVELS = ["green", "yellow", "orange", "red"]


def _ts(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):  # epoch ms
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).isoformat(timespec="seconds")
    s = str(v)
    if "T" in s and not s.endswith("Z") and "+" not in s[10:]:
        s += "+00:00"
    return s.replace("Z", "+00:00")


def _get(url, params=None, timeout=45):
    r = requests.get(url, params=params, headers=UA, timeout=timeout)
    r.raise_for_status()
    return r.json()


# --------------------------------------------------------------------------- GDACS
GDACS_KIND = {"TC": "cyclone", "FL": "flood", "EQ": "earthquake", "VO": "volcano",
              "WF": "wildfire", "DR": "drought"}


def gdacs() -> list[dict]:
    out = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=10)
    for page in (1, 2, 3):
        j = _get("https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH",
                 {"eventlist": "TC;FL;EQ;VO;WF;DR", "alertlevel": "Green;Orange;Red",
                  "pagenumber": page})
        feats = j.get("features", [])
        for f in feats:
            p = f["properties"]
            to = _ts(p.get("todate"))
            current = str(p.get("iscurrent")).lower() == "true"
            if not current and to and datetime.fromisoformat(to) < cutoff:
                continue
            lon, lat = (f["geometry"]["coordinates"][:2] if f["geometry"]["type"] == "Point"
                        else (None, None))
            sev = (p.get("severitydata") or {}).get("severitytext") or ""
            level = (p.get("alertlevel") or "green").lower()
            if p["eventtype"] == "TC":  # GDACS rates impact on people; also respect wind strength
                m = re.search(r"wind speed of (\d+)", sev)
                kmh = int(m.group(1)) if m else 0
                floor = "orange" if kmh >= 178 else "yellow" if kmh >= 119 else "green"
                level = max(level, floor, key=LEVELS.index)
            out.append({
                "source": "GDACS",
                "source_id": f"{p['eventtype']}{p['eventid']}",
                "kind": GDACS_KIND.get(p["eventtype"], p["eventtype"].lower()),
                "title": p.get("name") or p.get("eventname") or "GDACS event",
                "level": level,
                "lat": lat, "lon": lon,
                "url": (p.get("url") or {}).get("report"),
                "details": f"{sev}. {p.get('country') or ''}".strip(" ."),
                "started": _ts(p.get("fromdate")), "updated": to,
            })
        if len(feats) < 100:
            break
    return out


# --------------------------------------------------------------------------- USGS
def usgs() -> list[dict]:
    j = _get("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson")
    out = []
    for f in j["features"]:
        p = f["properties"]
        mag = p.get("mag") or 0
        level = p.get("alert") or ("red" if mag >= 7 else "orange" if mag >= 6.3
                                   else "yellow" if mag >= 5.5 else "green")
        if p.get("tsunami") and level in ("green", "yellow"):
            level = "orange"
        lon, lat = f["geometry"]["coordinates"][:2]
        out.append({
            "source": "USGS", "source_id": f["id"], "kind": "earthquake",
            "title": p.get("title") or f"M{mag} earthquake",
            "level": level, "lat": lat, "lon": lon, "url": p.get("url"),
            "details": ("Tsunami possible - check official warnings. " if p.get("tsunami") else "")
                       + f"Magnitude {mag}, depth {f['geometry']['coordinates'][2]:.0f} km.",
            "started": _ts(p.get("time")), "updated": _ts(p.get("updated")),
        })
    return out


# --------------------------------------------------------------------------- NASA EONET
EONET_KIND = {"severeStorms": "storm", "wildfires": "wildfire", "volcanoes": "volcano",
              "floods": "flood", "landslides": "landslide"}


def eonet() -> list[dict]:
    j = _get("https://eonet.gsfc.nasa.gov/api/v3/events",
             {"status": "open", "days": 20, "category": ",".join(EONET_KIND)})
    out = []
    for e in j.get("events", []):
        kind = EONET_KIND.get(e["categories"][0]["id"])
        if not kind or not e.get("geometry"):
            continue
        g = e["geometry"][-1]  # latest position (storm tracks have many)
        coords = g["coordinates"]
        if g["type"] != "Point":
            coords = coords[0][0]
        level = "green"
        if kind == "storm":
            kts = g.get("magnitudeValue") or 0
            level = "red" if kts >= 96 else "orange" if kts >= 64 else "yellow"  # major / hurricane / storm
            if kts:
                kind = "cyclone" if kts >= 34 else "storm"
        elif kind in ("volcano", "flood", "landslide"):
            level = "yellow"
        out.append({
            "source": "NASA", "source_id": e["id"], "kind": kind, "title": e["title"],
            "level": level, "lat": coords[1], "lon": coords[0],
            "url": (e.get("sources") or [{}])[0].get("url") or e.get("link"),
            "details": (f"{g.get('magnitudeValue')} {g.get('magnitudeUnit')}"
                        if g.get("magnitudeValue") else ""),
            "started": _ts(e["geometry"][0]["date"]), "updated": _ts(g["date"]),
            "track": [[p["coordinates"][1], p["coordinates"][0]] for p in e["geometry"]
                      if p["type"] == "Point"][-40:] if kind in ("cyclone", "storm") else None,
        })
    return out


# --------------------------------------------------------------------------- NOAA NHC
NHC_CLASS = {"HU": "Hurricane", "TS": "Tropical Storm", "TD": "Tropical Depression",
             "STS": "Subtropical Storm", "STD": "Subtropical Depression",
             "PTC": "Potential Tropical Cyclone", "PC": "Post-tropical Cyclone"}


def nhc() -> list[dict]:
    j = _get("https://www.nhc.noaa.gov/CurrentStorms.json")
    out = []
    for s in j.get("activeStorms", []):
        kt = float(s.get("intensity") or 0)
        cls = s.get("classification", "")
        level = "red" if kt >= 96 else "orange" if kt >= 64 else "yellow" if kt >= 34 else "green"
        out.append({
            "source": "NOAA", "source_id": s.get("id"), "kind": "cyclone",
            "title": f"{NHC_CLASS.get(cls, cls)} {s.get('name', '')}".strip(),
            "level": level, "lat": s.get("latitudeNumeric"), "lon": s.get("longitudeNumeric"),
            "url": (s.get("publicAdvisory") or {}).get("url") or "https://www.nhc.noaa.gov/",
            "details": f"Max winds {kt:.0f} kt ({kt * 1.852:.0f} km/h), moving "
                       f"{s.get('movementDir', '?')}° at {s.get('movementSpeed', '?')} kt.",
            "started": _ts(s.get("lastUpdate")), "updated": _ts(s.get("lastUpdate")),
        })
    return out


FEEDS = {"GDACS": gdacs, "USGS": usgs, "NASA": eonet, "NOAA": nhc}


def poll_all() -> tuple[list[dict], dict]:
    """Return (events, status) where status[source] = {"ok": bool, "count"|"error", "at"}."""
    events, status = [], {}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for name, fn in FEEDS.items():
        try:
            ev = [e for e in fn() if e.get("lat") is not None and e.get("lon") is not None]
            events += ev
            status[name] = {"ok": True, "count": len(ev), "at": now}
        except Exception as exc:
            log.warning("Feed %s failed: %s", name, exc)
            status[name] = {"ok": False, "error": str(exc)[:200], "at": now}
    return events, status
