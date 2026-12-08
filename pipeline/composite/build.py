"""Build the composite cloud-opacity map (same format as the primary)."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable
from pathlib import Path

import numpy as np

from . import background, geo, mosaic, opacity, sources

log = logging.getLogger(__name__)

W = 8192
SATS = ("goes19", "goes18", "himawari9", "meteosat12", "meteosat9")
LON0 = {"goes19": -75.2, "goes18": -137.2, "himawari9": 140.7, "meteosat12": 0.0, "meteosat9": 45.5}
MAX_MISSING = 1


@dataclass
class Composite:
    observed_at: datetime | None
    sats: dict[str, dict]                          # name -> {"time", "status"}
    op: np.ndarray | None = None                   # uint8 8192x4096
    raw_small: np.ndarray | None = None            # 0..1 float, 2048 grid (for tone fitting)
    bt_small: np.ndarray | None = None
    filled_from_prev: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def fetch(now: datetime, w: int = W, at: datetime | None = None) -> tuple[list[sources.Scene], dict[str, dict]]:
    """Newest scene of each satellite no older than 60 min (relative to `at` or now)."""
    ref = at or now

    def one(name):
        try:
            if name.startswith("goes"):
                k = sources.newest_goes(name, ref)
                return name, sources.read_goes(name, k) if k else None, "missing or older than 60 min" if not k else "ok"
            if name == "himawari9":
                ks = sources.newest_himawari(ref)
                return name, sources.read_himawari(ks) if ks else None, "missing or older than 60 min" if not ks else "ok"
            layer = sources.METEOSAT[name][0]
            # historical runs (bootstrap): :00 and :30 are valid slots for both layers
            t = sources.wms_latest(layer) if at is None else at.replace(minute=at.minute - at.minute % 30, second=0, microsecond=0)
            if t is None or not (0 <= (ref - t).total_seconds() <= sources.MAX_AGE.total_seconds()):
                return name, None, f"newest image {t:%H:%M} older than 60 min" if t else "no time dimension"
            return name, sources.read_meteosat(name, t, w), "ok"
        except Exception as e:  # noqa: BLE001 - a broken source counts as missing
            log.warning("%s failed: %s", name, e)
            return name, None, f"error: {e}"[:200]

    with ThreadPoolExecutor(5) as ex:
        res = list(ex.map(one, SATS))
    scenes = [s for _, s, _ in res if s is not None]
    status = {n: {"status": st, "time": s.time.strftime("%Y-%m-%dT%H:%M:%SZ") if s else None} for n, s, st in res}
    return scenes, status


def fill_polar(a: np.ndarray) -> np.ndarray:
    """Fill NaN beyond geostationary coverage (|lat| > 60) with the mean of the
    62-70 deg ring of that hemisphere. The pole cleanup then fades this into
    a soft field, so no edge shows."""
    lat = geo.grid(a.shape[1])[0]
    out = a.copy()
    for hemi in (1, -1):
        ring = (hemi * lat >= 62) & (hemi * lat <= 70)
        polar = hemi * lat > 60
        with np.errstate(invalid="ignore"):
            m = np.nanmean(a[ring])
        blk = out[polar]
        blk[np.isnan(blk)] = m if np.isfinite(m) else 0
        out[polar] = blk
    return out


def build(now: datetime, bg: background.Background, lut: list[int] | None,
          prev: Callable[[list[str]], np.ndarray | None], *, at: datetime | None = None,
          update_bg: bool = True) -> Composite:
    """`prev(missing)` returns the previous composite (uint8, 8192 grid) if it
    may fill the missing satellites' area, else None; it is only called when a
    satellite is missing."""
    scenes, status = fetch(now, W, at)
    missing = [n for n in SATS if status[n]["status"] != "ok"]
    times = [s.time for s in scenes]
    c = Composite(min(times) if times else None, status)
    if len(missing) > MAX_MISSING:
        c.reasons.append(f"{len(missing)} satellites missing: " + ", ".join(f"{n} ({status[n]['status']})" for n in missing))
        return c

    bt, _, _ = mosaic.blend(scenes, W)
    c.bt_small = background.downsample(bt)
    ref_t = c.observed_at
    stored = bg.current(ref_t)
    bg_eff = background.effective(stored, c.bt_small)
    if update_bg:
        bg.update(ref_t, c.bt_small)
    raw = opacity.raw(bt, opacity.upsample(bg_eff, W))
    c.raw_small = background.downsample(raw)
    op = opacity.apply_lut(raw, lut)

    # A missing satellite leaves a gap inside the coverage band: fill it from
    # the previous composite, then extend the edge values over the poles.
    gap = np.isnan(op) & (np.abs(geo.grid(W)[0])[:, None] <= 60)
    if missing and gap.any():
        prev = prev(missing)
        if prev is not None and prev.shape == op.shape:
            op = np.where(np.isnan(op) & (np.abs(geo.grid(W)[0])[:, None] <= geo.MAX_ARC_DEG), prev.astype(np.float32), op)
            c.filled_from_prev = missing
        else:
            c.reasons.append(f"{missing[0]} missing and no previous composite to fill its area")
            return c
    op = fill_polar(op)
    op = np.where(np.isnan(op), np.nanmean(op), op)
    c.op = np.clip(op + 0.5, 0, 255).astype(np.uint8)
    return c


class DirStore:
    """Local stand-in for Remote in tests: read/write relative paths under a folder."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def read(self, rel: str) -> bytes | None:
        p = self.root / rel
        return p.read_bytes() if p.exists() else None

    def write(self, rel: str, data: bytes) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
