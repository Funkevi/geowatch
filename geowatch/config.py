"""Runtime settings, read from environment variables (or a .env-style shell export)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _f(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


@dataclass
class Thresholds:
    """Spectral thresholds for the rule-based detectors.

    These are sensible global starting points for Sentinel-2 L2A surface
    reflectance. Calibrate them against local ground truth before relying on
    alerts for enforcement.
    """

    forest_ndvi: float = _f("GW_FOREST_NDVI", 0.60)        # NDVI above this = forest/dense vegetation
    veg_ndvi: float = _f("GW_VEG_NDVI", 0.40)              # NDVI above this = vegetated
    clearcut_dndvi: float = _f("GW_CLEARCUT_DNDVI", -0.30)  # NDVI drop for clear-cut
    clearcut_ndvi_after: float = _f("GW_CLEARCUT_NDVI_AFTER", 0.40)
    degradation_dndvi: float = _f("GW_DEGRADATION_DNDVI", -0.12)
    bare_bsi: float = _f("GW_BARE_BSI", 0.05)              # Bare Soil Index above this = bare ground
    mining_bsi: float = _f("GW_MINING_BSI", 0.12)          # very bright bare ground typical of pits/spoil
    mining_ndvi_after: float = _f("GW_MINING_NDVI_AFTER", 0.20)
    mining_dbsi: float = _f("GW_MINING_DBSI", 0.10)
    water_mndwi: float = _f("GW_WATER_MNDWI", 0.10)
    turbid_red: float = _f("GW_TURBID_RED", 0.06)          # red reflectance of sediment-laden ponds
    pond_search_px: int = int(_f("GW_POND_SEARCH_PX", 10))  # new ponds within N px of new bare ground
    burn_dnbr: float = _f("GW_BURN_DNBR", 0.27)
    min_area_ha: dict = field(default_factory=lambda: {
        "deforestation": _f("GW_MIN_HA_DEFOREST", 0.5),
        "degradation": _f("GW_MIN_HA_DEGRADATION", 1.0),
        "mining": _f("GW_MIN_HA_MINING", 0.3),
        "burn_scar": _f("GW_MIN_HA_BURN", 1.0),
        "flooding": _f("GW_MIN_HA_FLOOD", 2.0),
        "geology_anomaly": _f("GW_MIN_HA_GEOLOGY", 2.0),
    })


@dataclass
class Settings:
    data_dir: Path = Path(os.environ.get("GW_DATA_DIR", ROOT / "data"))
    db_path: Path = Path(os.environ.get("GW_DB", ROOT / "data" / "geowatch.db"))
    stac_url: str = os.environ.get(
        "GW_STAC_URL", "https://planetarycomputer.microsoft.com/api/stac/v1"
    )
    max_scene_cloud: float = _f("GW_MAX_SCENE_CLOUD", 60)
    max_pixels: float = _f("GW_MAX_PIXELS", 2_500_000)  # resolution auto-coarsens above this
    haze_scene_hot: float = _f("GW_HAZE_SCENE_HOT", 0.03)  # drop dates with median HOT above
    haze_pixel_hot: float = _f("GW_HAZE_PIXEL_HOT", 0.03)  # mask pixels this far above scene HOT
    window_days: int = int(_f("GW_WINDOW_DAYS", 90))      # length of each compositing window
    max_area_km2: float = _f("GW_MAX_AREA_KM2", 2500)     # largest area one watch may cover
    max_scenes_per_tile: int = int(_f("GW_MAX_SCENES_PER_TILE", 10))  # clearest N per tile
    claude_model: str = os.environ.get("GW_CLAUDE_MODEL", "claude-opus-5-5")
    use_claude: bool = os.environ.get("GW_USE_CLAUDE", "1") == "1"
    alert_webhook: str | None = os.environ.get("GW_ALERT_WEBHOOK") or None
    # contact the push services (Google, Apple, Mozilla) can reach if this server misbehaves
    push_contact: str = os.environ.get("GW_PUSH_CONTACT", "mailto:geowatch-admin@example.com")
    # password for the app when it is reachable from other devices (empty = no password)
    access_token: str = os.environ.get("GW_ACCESS_TOKEN", "")
    scheduler_check_minutes: int = int(_f("GW_SCHEDULER_MINUTES", 60))
    thresholds: Thresholds = field(default_factory=Thresholds)


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
