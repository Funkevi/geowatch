"""Automatic change detection between a baseline and a current composite.

Detected classes:
  deforestation    forest (high NDVI) cleared to non-forest
  degradation      partial canopy loss inside forest (selective logging, thinning)
  mining           new bright bare ground / excavation, plus new sediment-laden ponds
                   next to it (pits, tailings, alluvial/galamsey-type workings)
  burn_scar        fire-driven loss (large dNBR), kept separate from clearing
  geology_anomaly  iron-oxide / clay-alteration anomalies on exposed ground

Mining findings are checked against optional licensed-concession and protected-area
polygons, so a pit outside every licence is flagged as possibly illegal.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage

from .config import Thresholds, settings
from .indices import compute_indices

EIGHT = np.ones((3, 3), dtype=bool)


@dataclass
class DetectionResult:
    masks: dict[str, np.ndarray]
    findings: list[dict] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    layers_before: dict[str, np.ndarray] = field(default_factory=dict)
    layers_after: dict[str, np.ndarray] = field(default_factory=dict)


# --------------------------------------------------------------------------- pixel rules

def classify(before: dict[str, np.ndarray], after: dict[str, np.ndarray],
             th: Thresholds | None = None) -> tuple[dict[str, np.ndarray], dict, dict]:
    """Return per-class boolean masks plus the index layers for both dates."""
    th = th or settings.thresholds
    ib, ia = compute_indices(before), compute_indices(after)
    valid = np.isfinite(ib["ndvi"]) & np.isfinite(ia["ndvi"])

    dndvi = ia["ndvi"] - ib["ndvi"]
    dbsi = ia["bsi"] - ib["bsi"]
    dnbr = ib["nbr"] - ia["nbr"]

    water_b = ib["mndwi"] > th.water_mndwi
    water_a = ia["mndwi"] > th.water_mndwi
    forest_b = (ib["ndvi"] > th.forest_ndvi) & ~water_b
    veg_b = (ib["ndvi"] > th.veg_ndvi) & ~water_b
    bare_b = ib["bsi"] > th.bare_bsi

    # --- burn scars: big NBR drop from vegetated ground, not open water now
    # (charred ground has SWIR-2 >= NIR, i.e. NBR near/below zero; cleared slash or pasture does not)
    burn = valid & veg_b & (dnbr > th.burn_dnbr) & (ia["nbr"] < 0.1) & ~water_a

    # --- mining / excavation: previously vegetated or non-bare ground that is now very bright bare soil
    new_bare = (valid & ~water_a & (ia["bsi"] > th.mining_bsi)
                & (ia["ndvi"] < th.mining_ndvi_after) & (dbsi > th.mining_dbsi)
                & (veg_b | ~bare_b))
    # new turbid ponds (pit lakes, tailings, sluicing) close to new bare ground
    new_water = valid & water_a & ~water_b & (ia["red"] > th.turbid_red)
    near_bare = ndimage.binary_dilation(new_bare, structure=EIGHT, iterations=th.pond_search_px)
    mining = new_bare | (new_water & near_bare)
    burn &= ~mining

    # --- flooding / river overflow: land that is open water now but was dry in the same
    # season a year earlier (new ponds beside fresh excavation are already counted as mining)
    flooding = valid & water_a & ~water_b & ~mining

    # --- deforestation: forest cleared, excluding pixels explained by mining, fire or flooding
    # cleared = large NDVI drop that leaves non-forest, or any real drop to sparse cover
    no_longer_forest = ia["ndvi"] < th.forest_ndvi
    clearcut = (valid & forest_b & ~mining & ~burn & ~flooding & no_longer_forest
                & ((dndvi < th.clearcut_dndvi)
                   | ((dndvi < th.degradation_dndvi) & (ia["ndvi"] < th.clearcut_ndvi_after))))
    degradation = (valid & forest_b & (dndvi < th.degradation_dndvi)
                   & ~clearcut & ~mining & ~burn & ~flooding)

    masks = {
        "deforestation": clearcut,
        "degradation": degradation,
        "mining": mining,
        "burn_scar": burn,
        "flooding": flooding,
    }
    masks = {k: _clean(v) for k, v in masks.items()}

    # --- geology: alteration anomalies on currently exposed ground
    masks["geology_anomaly"], geo_stats = _geology(ia, valid, th)

    layers = {"dndvi": dndvi, "dbsi": dbsi, "dnbr": dnbr, "valid": valid, "geo_stats": geo_stats,
              "forest_b": forest_b, "forest_a": (ia["ndvi"] > th.forest_ndvi) & ~water_a,
              "bare_a": ia["bsi"] > th.bare_bsi, "water_a": water_a, "water_b": water_b}
    return masks, ib | {"_layers": layers}, ia


def _clean(mask: np.ndarray) -> np.ndarray:
    """Remove salt-and-pepper noise (single pixels, thin slivers along edges)."""
    m = ndimage.binary_opening(mask, structure=np.ones((2, 2), dtype=bool))
    return ndimage.binary_closing(m, structure=EIGHT) & (mask | m)


def _geology(ia: dict, valid: np.ndarray, th: Thresholds):
    exposed = valid & (ia["bsi"] > th.bare_bsi) & (ia["ndvi"] < 0.25) & (ia["mndwi"] < 0)
    stats: dict = {"exposed_pixels": int(exposed.sum())}
    anomaly = np.zeros_like(exposed)
    if exposed.sum() < 500:
        stats["note"] = "too little exposed ground for mineral mapping"
        return anomaly, stats
    for key in ("iron_oxide", "clay_hydroxyl", "ferrous"):
        vals = ia[key][exposed]
        mu, sd = float(np.nanmean(vals)), float(np.nanstd(vals))
        stats[key] = {"mean": round(mu, 4), "std": round(sd, 4),
                      "p95": round(float(np.nanpercentile(vals, 95)), 4)}
        if key != "ferrous" and sd > 0:
            anomaly |= exposed & (ia[key] > mu + 2 * sd)
    return _clean(anomaly), stats


# --------------------------------------------------------------------------- vectorising

def _load_shapes(fc: dict | None):
    if not fc:
        return None
    from shapely.geometry import shape
    from shapely.ops import unary_union

    feats = fc.get("features", [fc]) if isinstance(fc, dict) else fc
    geoms = [shape(f.get("geometry", f)) for f in feats if f]
    return unary_union(geoms) if geoms else None


def _severity(kind: str, area: float, legal: str | None, protected: bool) -> str:
    if kind == "geology_anomaly":
        return "info"
    if protected and kind in ("mining", "deforestation", "degradation"):
        return "critical"
    if kind == "mining":
        return {"unlicensed": "high", "licensed": "low"}.get(legal or "", "medium" if area < 5 else "high")
    if kind == "deforestation":
        return "high" if area >= 10 else "medium" if area >= 2 else "low"
    if kind == "burn_scar":
        return "medium" if area >= 5 else "low"
    if kind == "flooding":
        return "high" if area >= 50 else "medium" if area >= 10 else "low"
    return "medium" if area >= 10 else "low"


def vectorize(masks: dict[str, np.ndarray], ib: dict, ia: dict, transform, crs: str,
              resolution: float, clear_before: np.ndarray | None = None,
              clear_after: np.ndarray | None = None, concessions: dict | None = None,
              protected_areas: dict | None = None, th: Thresholds | None = None,
              max_per_class: int = 300) -> list[dict]:
    from rasterio.features import shapes as rio_shapes
    from rasterio.warp import transform_geom
    from shapely.geometry import mapping, shape
    from shapely.ops import unary_union

    th = th or settings.thresholds
    layers = ib["_layers"]
    px_ha = resolution * resolution / 10_000
    conc = _load_shapes(concessions)
    prot = _load_shapes(protected_areas)
    findings: list[dict] = []

    for kind, mask in masks.items():
        labels, n = ndimage.label(mask, structure=EIGHT)
        if n == 0:
            continue
        sizes = ndimage.sum(mask, labels, index=np.arange(1, n + 1)) * px_ha
        keep = [i + 1 for i, s in enumerate(sizes) if s >= th.min_area_ha.get(kind, 0.5)]
        keep = sorted(keep, key=lambda i: -sizes[i - 1])[:max_per_class]
        if not keep:
            continue
        keep_set = set(keep)
        lab = np.where(np.isin(labels, keep), labels, 0).astype("int32")

        polys: dict[int, list] = {}
        for geom, val in rio_shapes(lab, mask=lab > 0, transform=transform):
            if int(val) in keep_set:
                polys.setdefault(int(val), []).append(shape(geom))

        for lid, parts in polys.items():
            comp = labels == lid
            g_utm = unary_union(parts).simplify(resolution / 2)
            g_ll = shape(transform_geom(crs, "EPSG:4326", mapping(g_utm)))
            area = float(sizes[lid - 1])
            c = g_ll.centroid

            metrics = {
                "mean_dndvi": _mean(layers["dndvi"], comp),
                "mean_dbsi": _mean(layers["dbsi"], comp),
                "mean_dnbr": _mean(layers["dnbr"], comp),
                "ndvi_before": _mean(ib["ndvi"], comp),
                "ndvi_after": _mean(ia["ndvi"], comp),
                "bsi_after": _mean(ia["bsi"], comp),
                "iron_oxide_after": _mean(ia["iron_oxide"], comp),
                "clay_hydroxyl_after": _mean(ia["clay_hydroxyl"], comp),
            }
            obs = None
            if clear_before is not None and clear_after is not None:
                obs = int(min(np.median(clear_before[comp]), np.median(clear_after[comp])))
                metrics["clear_observations"] = obs

            in_prot = bool(prot is not None and g_ll.intersects(prot))
            legal = None
            if kind == "mining":
                if conc is None:
                    legal = "unknown"
                else:
                    inside = g_ll.intersection(conc).area / max(g_ll.area, 1e-12)
                    legal = "licensed" if inside > 0.8 else "unlicensed"

            findings.append({
                "type": kind,
                "area_ha": round(area, 2),
                "confidence": _confidence(kind, metrics, obs),
                "lon": round(c.x, 6),
                "lat": round(c.y, 6),
                "legal_status": legal,
                "in_protected_area": in_prot,
                "severity": _severity(kind, area, legal, in_prot),
                "metrics": metrics,
                "geometry": mapping(g_ll),
            })

    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    findings.sort(key=lambda f: (order[f["severity"]], -f["area_ha"]))
    return findings


def _mean(arr: np.ndarray, m: np.ndarray) -> float | None:
    v = arr[m]
    v = v[np.isfinite(v)]
    return round(float(v.mean()), 4) if v.size else None


def _confidence(kind: str, m: dict, obs: int | None) -> float:
    if kind in ("deforestation", "degradation"):
        mag = abs(m["mean_dndvi"] or 0) / 0.5
    elif kind == "mining":
        mag = max((m["mean_dbsi"] or 0) / 0.3, abs(m["mean_dndvi"] or 0) / 0.5)
    elif kind == "burn_scar":
        mag = (m["mean_dnbr"] or 0) / 0.6
    elif kind == "flooding":
        mag = 0.8
    else:
        mag = 0.5
    obs_factor = 1.0 if obs is None else min(1.0, 0.4 + 0.2 * obs)  # few clear looks -> lower trust
    return round(float(np.clip(mag, 0, 1) * obs_factor), 2)


# --------------------------------------------------------------------------- summary

def summarize(masks: dict, ib: dict, ia: dict, resolution: float, findings: list[dict]) -> dict:
    layers = ib["_layers"]
    px_ha = resolution * resolution / 10_000
    valid = layers["valid"]
    by_type: dict = {}
    for f in findings:
        t = by_type.setdefault(f["type"], {"count": 0, "area_ha": 0.0, "by_severity": {}})
        t["count"] += 1
        t["area_ha"] = round(t["area_ha"] + f["area_ha"], 2)
        t["by_severity"][f["severity"]] = t["by_severity"].get(f["severity"], 0) + 1
    mining = [f for f in findings if f["type"] == "mining"]
    return {
        "resolution_m": resolution,
        "valid_fraction": round(float(valid.mean()), 3),
        "analysed_area_ha": round(float(valid.sum() * px_ha), 1),
        "forest_before_ha": round(float(layers["forest_b"].sum() * px_ha), 1),
        "forest_after_ha": round(float(layers["forest_a"].sum() * px_ha), 1),
        "bare_after_ha": round(float(layers["bare_a"].sum() * px_ha), 1),
        "water_before_ha": round(float(layers["water_b"].sum() * px_ha), 1),
        "water_after_ha": round(float(layers["water_a"].sum() * px_ha), 1),
        "findings_by_type": by_type,
        # total changed area per class from the full masks (findings are capped per class
        # and exclude patches below the minimum size)
        "total_changed_area_ha": {k: round(float(m.sum() * px_ha), 1) for k, m in masks.items()},
        "possible_illegal_mining_sites": sum(1 for f in mining if f["legal_status"] == "unlicensed"),
        "alerts_in_protected_areas": sum(1 for f in findings if f["in_protected_area"]),
        "geology": layers["geo_stats"],
    }


def run_detection(before: dict, after: dict, transform, crs: str, resolution: float,
                  clear_before=None, clear_after=None, concessions=None,
                  protected_areas=None, th: Thresholds | None = None) -> DetectionResult:
    masks, ib, ia = classify(before, after, th)
    findings = vectorize(masks, ib, ia, transform, crs, resolution, clear_before, clear_after,
                         concessions, protected_areas, th)
    stats = summarize(masks, ib, ia, resolution, findings)
    return DetectionResult(masks=masks, findings=findings, stats=stats,
                           layers_before=ib, layers_after=ia)
