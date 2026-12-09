"""End-to-end monitoring pipeline for one watched area.

fetch baseline + current composites -> detect changes -> save GeoJSON/PNGs ->
write AI report -> store alerts -> push notifications for serious alerts.
"""

from __future__ import annotations

import json
import logging
import traceback
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image

from . import store
from .config import settings
from .detect import run_detection
from .imagery import default_periods, load_composite, pick_resolution
from .report import generate_report

log = logging.getLogger(__name__)

CHANGE_COLORS = {  # RGBA for the change-map overlay
    "deforestation": (230, 40, 40, 220),
    "degradation": (255, 150, 30, 200),
    "mining": (220, 40, 220, 230),
    "burn_scar": (255, 230, 40, 200),
    "geology_anomaly": (40, 220, 230, 160),
    "flooding": (40, 110, 255, 210),
}


def _rgb_png(bands: dict, path: Path, max_side=1024):
    rgb = np.dstack([bands["B04"], bands["B03"], bands["B02"]])
    finite = rgb[np.isfinite(rgb)]
    lo, hi = (np.percentile(finite, [2, 98]) if finite.size else (0, 0.3))
    img = np.clip((rgb - lo) / max(hi - lo, 1e-6), 0, 1)
    img = np.nan_to_num(img, nan=0.0)
    _save(Image.fromarray((img * 255).astype("uint8"), "RGB"), path, max_side)


def _change_png(masks: dict, shape, path: Path, max_side=1024):
    out = np.zeros((*shape, 4), dtype="uint8")
    for kind in ("geology_anomaly", "flooding", "degradation", "burn_scar", "deforestation", "mining"):
        out[masks[kind]] = CHANGE_COLORS[kind]
    _save(Image.fromarray(out, "RGBA"), path, max_side)


def _save(img: Image.Image, path: Path, max_side: int):
    img.thumbnail((max_side, max_side), Image.NEAREST)
    img.save(path)


def _notify(aoi: dict, run_id: int, findings: list[dict]):
    if not settings.alert_webhook:
        return
    serious = [f for f in findings if f["severity"] in ("critical", "high")]
    if not serious:
        return
    import requests

    lines = [f"GeoWatch: {len(serious)} serious alert(s) in '{aoi['name']}' (run {run_id})"]
    for f in serious[:10]:
        extra = " - possible illegal mining" if f["legal_status"] == "unlicensed" else ""
        extra += " - IN PROTECTED AREA" if f["in_protected_area"] else ""
        lines.append(f"• [{f['severity'].upper()}] {f['type']} {f['area_ha']} ha at "
                     f"{f['lat']}, {f['lon']}{extra}")
    try:  # Slack/Teams/Discord-style incoming webhook
        requests.post(settings.alert_webhook, json={"text": "\n".join(lines)}, timeout=15)
    except Exception as exc:
        log.warning("Webhook failed: %s", exc)


def run_aoi(aoi_id: int, baseline: tuple[date, date] | None = None,
            current: tuple[date, date] | None = None) -> dict:
    aoi = store.get_aoi(aoi_id)
    if not aoi:
        raise ValueError(f"AOI {aoi_id} not found")
    if baseline is None or current is None:
        baseline, current = default_periods()
    run_id = store.start_run(aoi_id, [d.isoformat() for d in baseline],
                             [d.isoformat() for d in current])
    out_dir = settings.data_dir / "runs" / str(run_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    log.info("Run %s: AOI '%s' baseline=%s current=%s", run_id, aoi["name"], baseline, current)

    def progress(msg):
        log.info("Run %s: %s", run_id, msg)
        store.set_progress(run_id, msg)

    try:
        bbox = tuple(aoi["bbox"])
        res = pick_resolution(bbox)
        progress("Step 1/4 - baseline imagery")
        before = load_composite(bbox, *baseline, resolution=res,
                                progress=lambda m: progress("Step 1/4 - " + m))
        after = load_composite(bbox, *current, resolution=res,
                               progress=lambda m: progress("Step 2/4 - " + m))

        progress("Step 3/4 - Detecting deforestation, mining and other changes")
        result = run_detection(before.bands, after.bands, after.transform, after.crs, res,
                               before.clear_obs, after.clear_obs,
                               aoi.get("concessions"), aoi.get("protected_areas"))
        stats = result.stats | {"scenes_baseline": len(before.scenes),
                                "scenes_current": len(after.scenes),
                                "hazy_dates_dropped": (before.hazy_dates or []) + (after.hazy_dates or [])}

        images = {"before": out_dir / "before.png", "after": out_dir / "after.png",
                  "change": out_dir / "change.png"}
        _rgb_png(before.bands, images["before"])
        _rgb_png(after.bands, images["after"])
        _change_png(result.masks, result.masks["mining"].shape, images["change"])
        (out_dir / "findings.geojson").write_text(json.dumps({
            "type": "FeatureCollection",
            "features": [{"type": "Feature", "geometry": f["geometry"],
                          "properties": {k: v for k, v in f.items() if k != "geometry"}}
                         for f in result.findings]}))

        run_meta = {"baseline": [d.isoformat() for d in baseline],
                    "current": [d.isoformat() for d in current]}
        progress("Step 4/4 - Writing the report")
        report_md, report_by = generate_report(aoi, run_meta, stats, result.findings, images)
        (out_dir / "report.md").write_text(report_md, encoding="utf-8")

        store.save_alerts(run_id, aoi_id, result.findings)
        store.finish_run(run_id, "done", stats=stats, report_md=report_md,
                         report_by=report_by, output_dir=str(out_dir))
        _notify(aoi, run_id, result.findings)
        log.info("Run %s done: %d findings, report by %s", run_id, len(result.findings), report_by)
    except Exception as exc:
        log.exception("Run %s failed", run_id)
        store.finish_run(run_id, "failed", error=f"{exc}\n{traceback.format_exc(limit=3)}",
                         output_dir=str(out_dir))
    return store.get_run(run_id)


def run_due():
    """Run every active AOI whose interval has elapsed (called by the scheduler)."""
    for aoi in store.due_aois():
        run_aoi(aoi["id"])
