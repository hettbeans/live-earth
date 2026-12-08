"""Blend satellite scenes into one global brightness-temperature map."""
from __future__ import annotations

import logging

import numpy as np

from . import geo
from .sources import Scene

log = logging.getLogger(__name__)
ROW_CHUNK = 512


def blend(scenes: list[Scene], w: int) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """Weighted mean BT on the w x w/2 grid.

    Returns (bt, weight_sum, per-satellite coverage masks at the same grid,
    True where that satellite contributes). bt is NaN where nothing does.
    """
    h = w // 2
    acc = np.zeros((h, w), np.float32)
    wsum = np.zeros((h, w), np.float32)
    cover: dict[str, np.ndarray] = {}
    lat_all, lon_all = geo.grid(w)
    for sc in scenes:
        cols = geo.lon_window(sc.lon0, w)
        rows = np.nonzero(np.abs(lat_all) <= geo.MAX_ARC_DEG + 1)[0]
        m = np.zeros((h, w), bool)
        for r0 in range(rows[0], rows[-1] + 1, ROW_CHUNK):
            r1 = min(r0 + ROW_CHUNK, rows[-1] + 1)
            la, lo = np.meshgrid(lat_all[r0:r1], lon_all[cols], indexing="ij")
            bt = sc.sample(la, lo)
            wt = geo.weight(geo.arc_deg(la, lo, sc.lon0))
            ok = np.isfinite(bt) & (wt > 0)
            wt = np.where(ok, wt, 0).astype(np.float32)
            acc[r0:r1, cols] += wt * np.where(ok, bt, 0)
            wsum[r0:r1, cols] += wt
            m[r0:r1, cols] = ok
        cover[sc.name] = m
        log.info("%s: %s, covers %.1f%% of grid", sc.name, sc.time.strftime("%H:%M"), m.mean() * 100)
    with np.errstate(invalid="ignore", divide="ignore"):
        bt = np.where(wsum > 0, acc / wsum, np.nan).astype(np.float32)
    return bt, wsum, cover


def footprint(lon0: float, w: int) -> np.ndarray:
    """Where a satellite at lon0 would contribute (weight > 0), on the w grid."""
    lat, lon = geo.grid(w)
    la, lo = np.meshgrid(lat, lon, indexing="ij")
    return geo.weight(geo.arc_deg(la, lo, lon0)) > 0
