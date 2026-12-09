"""Spectral indices computed from Sentinel-2 surface reflectance (0-1 floats).

Band names follow Sentinel-2: B02 blue, B03 green, B04 red, B08 NIR,
B11 SWIR-1 (1610 nm), B12 SWIR-2 (2190 nm).
"""

from __future__ import annotations

import numpy as np

EPS = 1e-6


def _nd(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return (a - b) / (a + b + EPS)


def compute_indices(b: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    blue, green, red, nir, sw1, sw2 = (b[k] for k in ("B02", "B03", "B04", "B08", "B11", "B12"))
    return {
        # vegetation vigour
        "ndvi": _nd(nir, red),
        # burn severity (NIR vs SWIR-2)
        "nbr": _nd(nir, sw2),
        # bare soil index: high over exposed soil, spoil heaps, pits
        "bsi": ((sw1 + red) - (nir + blue)) / ((sw1 + red) + (nir + blue) + EPS),
        # modified normalised difference water index
        "mndwi": _nd(green, sw1),
        # built-up index
        "ndbi": _nd(sw1, nir),
        # geology / mineral alteration ratios (classic ASTER/S2 analogues)
        "iron_oxide": red / (blue + EPS),     # ferric iron (hematite/goethite, gossans)
        "clay_hydroxyl": sw1 / (sw2 + EPS),   # Al-OH / Mg-OH clays, hydrothermal alteration
        "ferrous": sw1 / (nir + EPS),         # ferrous iron silicates
        "red": red,
    }
