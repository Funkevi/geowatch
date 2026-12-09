"""Detector tests on synthetic Sentinel-2 reflectance scenes (no network needed)."""

import numpy as np
from affine import Affine

from geowatch.detect import run_detection

# Typical surface reflectance spectra (B02, B03, B04, B08, B11, B12)
FOREST = (0.02, 0.04, 0.025, 0.35, 0.15, 0.07)
BARE_PIT = (0.12, 0.16, 0.22, 0.25, 0.38, 0.32)
TURBID_POND = (0.08, 0.12, 0.13, 0.08, 0.03, 0.02)
CLEARED = (0.05, 0.08, 0.09, 0.22, 0.22, 0.14)   # pasture/slash after clear-cut
BURNT = (0.03, 0.04, 0.05, 0.12, 0.16, 0.18)
FLOODWATER = (0.05, 0.07, 0.06, 0.04, 0.012, 0.006)  # river overflow onto forest/floodplain

BANDS = ("B02", "B03", "B04", "B08", "B11", "B12")
N = 200
RES = 10.0
# UTM zone 19S grid near Madre de Dios, Peru
TRANSFORM = Affine(RES, 0, 400000, 0, -RES, 8600000)
CRS = "EPSG:32719"


def scene(fill):
    rng = np.random.default_rng(0)
    return {b: np.full((N, N), v, "float32") + rng.normal(0, 0.004, (N, N)).astype("float32")
            for b, v in zip(BANDS, fill)}


def paint(img, sl, spectrum):
    for b, v in zip(BANDS, spectrum):
        img[b][sl] = v


def build():
    before = scene(FOREST)
    after = scene(FOREST)
    paint(after, np.s_[20:60, 20:60], CLEARED)       # 16 ha clear-cut
    paint(after, np.s_[120:160, 120:150], BARE_PIT)  # 12 ha open pit
    paint(after, np.s_[150:165, 152:170], TURBID_POND)  # tailings pond next to the pit
    paint(after, np.s_[20:50, 140:180], BURNT)       # 12 ha burn scar
    paint(after, np.s_[170:195, 10:60], FLOODWATER)  # 12.5 ha flooded land
    return before, after


def kinds(res):
    return {f["type"] for f in res.findings}


def test_detects_each_change_type():
    before, after = build()
    res = run_detection(before, after, TRANSFORM, CRS, RES)
    found = kinds(res)
    assert {"deforestation", "mining", "burn_scar", "flooding"} <= found, found
    flood = [f for f in res.findings if f["type"] == "flooding"]
    assert abs(sum(f["area_ha"] for f in flood) - 12.5) < 1.5
    assert not res.masks["deforestation"][180, 30] and not res.masks["mining"][180, 30]

    defo = [f for f in res.findings if f["type"] == "deforestation"]
    assert abs(sum(f["area_ha"] for f in defo) - 16) < 2

    mine = [f for f in res.findings if f["type"] == "mining"]
    assert sum(f["area_ha"] for f in mine) > 12  # pit + adjacent pond
    assert all(f["legal_status"] == "unknown" for f in mine)

    # clearing must not also be reported as mining, and vice versa
    assert res.masks["deforestation"][40, 40] and not res.masks["mining"][40, 40]
    assert res.masks["mining"][140, 135] and not res.masks["deforestation"][140, 135]
    # findings are in lon/lat
    assert all(-180 <= f["lon"] <= 180 and -90 <= f["lat"] <= 90 for f in res.findings)


def test_no_change_no_alerts():
    before = scene(FOREST)
    res = run_detection(before, scene(FOREST), TRANSFORM, CRS, RES)
    assert [f for f in res.findings if f["type"] != "geology_anomaly"] == []


def test_unlicensed_mining_and_protected_area():
    before, after = build()
    # a concession that covers only the clear-cut corner, not the pit
    from rasterio.warp import transform_geom
    from shapely.geometry import box, mapping

    corner = transform_geom(CRS, "EPSG:4326", mapping(box(400000, 8599000, 400700, 8599700)))
    whole = transform_geom(CRS, "EPSG:4326", mapping(box(400000, 8598000, 402000, 8600000)))
    res = run_detection(before, after, TRANSFORM, CRS, RES,
                        concessions={"type": "FeatureCollection",
                                     "features": [{"type": "Feature", "geometry": corner}]},
                        protected_areas={"type": "FeatureCollection",
                                         "features": [{"type": "Feature", "geometry": whole}]})
    mine = [f for f in res.findings if f["type"] == "mining"]
    assert mine and all(f["legal_status"] == "unlicensed" for f in mine)
    assert all(f["severity"] == "critical" for f in mine)  # inside protected area
    assert res.stats["possible_illegal_mining_sites"] == len(mine)


def test_cloud_gaps_are_ignored():
    before, after = build()
    for b in BANDS:
        after[b][20:60, 20:60] = np.nan  # clear-cut hidden by cloud in every image
    res = run_detection(before, after, TRANSFORM, CRS, RES)
    assert not res.masks["deforestation"][40, 40]
