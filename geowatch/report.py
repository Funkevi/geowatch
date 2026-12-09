"""Turn detection results into a written monitoring report.

With Claude available, the model reads the structured findings plus the before/after
imagery and writes an analyst-style report. Without it (no credentials, GW_USE_CLAUDE=0,
or an API error) a deterministic template report is produced instead.
"""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path

from .config import settings

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior remote-sensing analyst writing monitoring reports on \
deforestation, mining activity (including possible illegal/unlicensed mining) and surface \
geology from Sentinel-2 change detection.

You receive: the area name and coordinates, the baseline and current imagery periods, \
summary statistics, a list of automatically detected findings (type, area in hectares, \
confidence, location, licence status, protected-area overlap, spectral metrics), and \
true-color images for both periods plus a change map (red = deforestation, orange = \
degradation, magenta = mining, yellow = burn scar, blue = flooding / river overflow, \
cyan = geology anomaly). You may also receive live conditions: river-flow forecast, extreme \
weather forecast, and natural hazards (cyclones, floods, earthquakes, fires) near the area.

Write a Markdown report with these sections:
1. Executive summary (3-5 bullet points, most urgent first)
2. Deforestation and forest degradation
3. Mining activity and legality (call unlicensed mining "possible illegal mining" - the \
system cannot prove illegality, it only lacks a matching licence polygon)
4. Floods, fire and natural hazards (satellite-detected flooding, burn scars, river and \
weather forecasts, nearby cyclones/earthquakes - only those present in the data)
5. Geology and mineral indicators (iron-oxide, clay/hydroxyl alteration on exposed ground)
6. Priority sites for field verification (table: rank, type, lat, lon, area ha, reason)
7. Data quality and limitations

Rules: use only numbers present in the data; say when the imagery contradicts a finding \
(e.g. a 'mining' polygon that looks like a crop field or a river bank); keep it factual and \
concise; no speculation about who is responsible."""


def _img_block(path: Path) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(path.read_bytes()).decode()}}


def _payload(aoi: dict, run: dict, stats: dict, findings: list[dict]) -> dict:
    slim = [{k: v for k, v in f.items() if k != "geometry"} for f in findings[:60]]
    return {
        "area": {"name": aoi["name"], "bbox_lonlat": aoi["bbox"]},
        "baseline_period": run["baseline"],
        "current_period": run["current"],
        "statistics": stats,
        "findings_total": len(findings),
        "findings_top": slim,
        "live_conditions": {k: v for k, v in (aoi.get("conditions") or {}).items()
                            if k in ("river", "weather", "nearby")},
    }


def generate_report(aoi: dict, run: dict, stats: dict, findings: list[dict],
                    images: dict[str, Path] | None = None) -> tuple[str, str]:
    """Return (markdown, generator) where generator is 'claude' or 'template'."""
    if settings.use_claude:
        try:
            return _claude_report(aoi, run, stats, findings, images or {}), "claude"
        except Exception as exc:  # credentials missing, network, refusal...
            log.warning("Claude report failed, using template instead: %s", exc)
    return template_report(aoi, run, stats, findings), "template"


def _claude_report(aoi, run, stats, findings, images: dict[str, Path]) -> str:
    import anthropic

    client = anthropic.Anthropic()
    content: list[dict] = []
    for label, key in (("Baseline true color", "before"), ("Current true color", "after"),
                       ("Change map", "change")):
        p = images.get(key)
        if p and Path(p).exists():
            content += [{"type": "text", "text": f"{label}:"}, _img_block(Path(p))]
    content.append({"type": "text", "text": "Detection data (JSON):\n" +
                    json.dumps(_payload(aoi, run, stats, findings), indent=1, default=str)})

    kwargs = dict(
        model=settings.claude_model,
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        thinking={"type": "adaptive"},
        output_config={"effort": "high"},
        messages=[{"role": "user", "content": content}],
        betas=["server-side-fallback-2026-07-01"],
    )
    try:
        stream_ctx = client.beta.messages.stream(fallbacks="default", **kwargs)
    except TypeError:  # older SDK without the typed parameter
        stream_ctx = client.beta.messages.stream(extra_body={"fallbacks": "default"}, **kwargs)
    with stream_ctx as stream:
        msg = stream.get_final_message()

    if msg.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined: {getattr(msg, 'stop_details', None)}")
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    if not text:
        raise RuntimeError(f"empty response (stop_reason={msg.stop_reason})")
    return text


def template_report(aoi, run, stats, findings) -> str:
    bt = stats.get("findings_by_type", {})

    def area(t):
        return stats.get("total_changed_area_ha", {}).get(t, bt.get(t, {}).get("area_ha", 0))

    def count(t):
        return bt.get(t, {}).get("count", 0)

    lines = [
        f"# Monitoring report: {aoi['name']}",
        "",
        f"Baseline {run['baseline'][0]} to {run['baseline'][1]} vs current "
        f"{run['current'][0]} to {run['current'][1]} (Sentinel-2, {stats['resolution_m']} m).",
        "",
        "## Executive summary",
        f"- Deforestation: {count('deforestation')} patches, {area('deforestation')} ha",
        f"- Forest degradation: {count('degradation')} patches, {area('degradation')} ha",
        f"- Mining / excavation: {count('mining')} sites, {area('mining')} ha "
        f"({stats['possible_illegal_mining_sites']} without a matching licence)",
        f"- Burn scars: {count('burn_scar')} patches, {area('burn_scar')} ha",
        f"- Flooding (water where land was dry a year earlier): {count('flooding')} areas, "
        f"{area('flooding')} ha",
        f"- Alerts inside protected areas: {stats['alerts_in_protected_areas']}",
        f"- Forest cover: {stats['forest_before_ha']} ha -> {stats['forest_after_ha']} ha",
        "",
        "## Priority sites",
        "| # | Type | Severity | Lat | Lon | Area (ha) | Confidence | Licence |",
        "|---|------|----------|-----|-----|-----------|------------|---------|",
    ]
    for i, f in enumerate([f for f in findings if f["severity"] != "info"][:25], 1):
        lines.append(f"| {i} | {f['type']} | {f['severity']} | {f['lat']} | {f['lon']} | "
                     f"{f['area_ha']} | {f['confidence']} | {f['legal_status'] or '-'} |")
    geo = stats.get("geology", {})
    lines += ["", "## Geology indicators",
              f"Exposed ground analysed: {geo.get('exposed_pixels', 0)} px. "
              f"Anomaly zones: {count('geology_anomaly')}.",
              "", "```", json.dumps({k: v for k, v in geo.items() if k != 'exposed_pixels'},
                                    indent=1), "```",
              "", "## Limitations",
              f"- Valid (cloud-free in both periods) fraction of the area: {stats['valid_fraction']:.0%}",
              "- Rule-based spectral thresholds; verify priority sites in the field or with "
              "very-high-resolution imagery before acting.",
              "- 'Unlicensed' means no licensed-concession polygon covers the site; it is not "
              "proof of illegality."]
    return "\n".join(lines)
