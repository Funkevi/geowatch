"""Fetch cloud-masked Sentinel-2 L2A median composites from Microsoft Planetary Computer.

No account is needed: Planetary Computer signs the asset URLs anonymously.
"""

from __future__ import annotations

import logging
import math
import warnings
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import numpy as np

from .config import settings

log = logging.getLogger(__name__)

BANDS = ["B02", "B03", "B04", "B08", "B11", "B12"]
# Scene classification layer values that are usable (veg, bare, water, unclassified, snow)
SCL_VALID = (4, 5, 6, 7, 11)
# Processing baseline 04.00 (from 2022-01-25) adds +1000 to every reflectance DN
OFFSET_CHANGE = datetime(2022, 1, 25, tzinfo=timezone.utc)


@dataclass
class Composite:
    bands: dict[str, np.ndarray]   # reflectance 0-1, float32, NaN where no clear observation
    clear_obs: np.ndarray          # number of clear observations per pixel
    transform: object              # affine.Affine for the UTM grid
    crs: str                       # e.g. "EPSG:32735"
    resolution: float              # metres per pixel
    start: date
    end: date
    scenes: list[str]
    hazy_dates: list[str] = None


def utm_epsg(lon: float, lat: float) -> int:
    zone = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + zone


def bbox_area_m2(bbox: tuple[float, float, float, float]) -> float:
    minx, miny, maxx, maxy = bbox
    lat = math.radians((miny + maxy) / 2)
    w = (maxx - minx) * 111_320 * math.cos(lat)
    h = (maxy - miny) * 110_540
    return abs(w * h)


def pick_resolution(bbox) -> float:
    """10 m natively, coarsened for big areas so memory stays bounded."""
    res = math.sqrt(bbox_area_m2(bbox) / settings.max_pixels)
    return float(max(10, math.ceil(res / 10) * 10))


def search_items(bbox, start: date, end: date, max_cloud: float | None = None):
    import planetary_computer
    import pystac_client

    catalog = pystac_client.Client.open(settings.stac_url, modifier=planetary_computer.sign_inplace)
    search = catalog.search(
        collections=["sentinel-2-l2a"],
        bbox=bbox,
        datetime=f"{start.isoformat()}/{end.isoformat()}",
        query={"eo:cloud_cover": {"lt": max_cloud or settings.max_scene_cloud}},
    )
    items = list(search.items())
    # Keep only the clearest N scenes of each 100 km MGRS tile: far less to download,
    # and every tile of the area still gets covered.
    by_tile: dict[str, list] = {}
    for it in items:
        by_tile.setdefault(it.properties.get("s2:mgrs_tile", "?"), []).append(it)
    n = settings.max_scenes_per_tile
    kept = [it for tile in by_tile.values()
            for it in sorted(tile, key=lambda i: i.properties.get("eo:cloud_cover", 100))[:n]]
    log.info("Found %d Sentinel-2 scenes for %s..%s, using the %d clearest", len(items),
             start, end, len(kept))
    return kept


def load_composite(bbox, start: date, end: date, resolution: float | None = None,
                   progress=lambda msg: None) -> Composite:
    """Median of all clear (cloud/shadow-masked) observations between start and end."""
    import odc.stac

    progress(f"Searching Sentinel-2 imagery {start} to {end}")
    items = search_items(bbox, start, end)
    if not items:
        raise RuntimeError(f"No Sentinel-2 scenes between {start} and {end} for this area "
                           "(try a longer window or an earlier period)")
    progress(f"Downloading {len(items)} scenes for {start} to {end}")

    lon, lat = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    crs = f"EPSG:{utm_epsg(lon, lat)}"
    res = resolution or pick_resolution(bbox)

    ds = odc.stac.load(
        items,
        bands=BANDS + ["SCL"],
        bbox=bbox,
        crs=crs,
        resolution=res,
        groupby="solar_day",
        chunks={"x": 1024, "y": 1024},
        resampling={"SCL": "nearest", "*": "bilinear"},
    )

    ds = ds.compute()  # one read of the stack; bounded by settings.max_pixels
    times = ds.time.values.astype("datetime64[s]").astype(datetime)
    offsets = np.array(
        [1000.0 if t.replace(tzinfo=timezone.utc) >= OFFSET_CHANGE else 0.0 for t in times],
        dtype="float32",
    )[:, None, None]
    refl = {b: (ds[b].values.astype("float32") - offsets) / 10000.0 for b in BANDS}
    valid = np.isin(ds["SCL"].values, SCL_VALID) & (ds["B02"].values > 0)

    # Haze / smoke screening. SCL often labels thin haze and fire-season smoke as clear.
    # Haze Optimised Transform (HOT = blue - 0.5*red) is ~0.01 on clear vegetated scenes and
    # rises sharply under haze. Drop whole dates that are hazy, then mask local haze patches
    # (but not bright soil/sand, whose red reflectance is high - important for mining).
    hot = refl["B02"] - 0.5 * refl["B04"]
    dropped = []
    for t in range(len(times)):
        v = valid[t]
        if v.sum() < 0.05 * v.size:
            valid[t] = False
            continue
        med = float(np.nanmedian(hot[t][v]))
        if med > settings.haze_scene_hot:
            valid[t] = False
            dropped.append(times[t].date().isoformat())
            continue
        valid[t] &= ~((hot[t] > med + settings.haze_pixel_hot) & (refl["B04"][t] < 0.10))
    if dropped:
        log.info("Dropped %d hazy/smoky dates: %s", len(dropped), ", ".join(dropped))

    out: dict[str, np.ndarray] = {}
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN pixels -> NaN is intended
        for b in BANDS:
            out[b] = np.nanmedian(np.where(valid, refl[b], np.nan), axis=0).astype("float32")
    clear = valid.sum(axis=0).astype("int16")

    return Composite(
        bands=out,
        clear_obs=clear,
        transform=ds.odc.geobox.affine,
        crs=crs,
        resolution=res,
        start=start,
        end=end,
        scenes=[it.id for it in items],
        hazy_dates=dropped,
    )


def default_periods(today: date | None = None, window_days: int | None = None):
    """Current window = most recent N days; baseline = same season one year earlier.

    Comparing the same season avoids flagging normal dry-season leaf-off as forest loss.
    """
    today = today or date.today()
    w = window_days or settings.window_days
    cur = (today - timedelta(days=w), today)
    base = (cur[0] - timedelta(days=365), cur[1] - timedelta(days=365))
    return base, cur
