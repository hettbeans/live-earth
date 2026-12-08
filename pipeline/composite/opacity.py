"""Brightness temperature -> cloud opacity, and tone matching to the primary."""
from __future__ import annotations

import numpy as np
from PIL import Image

# Raw cloudiness: how much colder than the clear-sky background (K), plus a
# small absolute-coldness term. The background term keeps cold clear land
# (winter Siberia, desert nights) faint; the absolute term breaks the tie
# between the many pixels sitting at the background, so the tone curve fitted
# to the primary can reproduce its soft haze instead of flat black. The curve
# (fit_lut) sets the final look: thin cirrus faint, deep convection solid.
T_REF = 310.0                # K
ABS_WEIGHT = 0.25
SCALE = 80.0                 # K of combined signal for raw = 1
FIT_LAT = 60.0               # tone fit between 60S and 60N (same band as the cloud-fraction check)
LUT_EMA = 0.25               # weight of a new fit vs the stored curve


def upsample(a: np.ndarray, w: int) -> np.ndarray:
    return np.asarray(Image.fromarray(np.ascontiguousarray(a, np.float32)).resize((w, w // 2), Image.BILINEAR),
                      np.float32)


def raw(bt: np.ndarray, bg: np.ndarray) -> np.ndarray:
    """0..1 float32, NaN where bt is NaN."""
    with np.errstate(invalid="ignore"):
        d = np.maximum(bg - bt, 0) + ABS_WEIGHT * np.maximum(T_REF - bt, 0)
        out = np.clip(d / SCALE, 0, 1)
    out[np.isnan(bt)] = np.nan
    return out.astype(np.float32)


def apply_lut(op: np.ndarray, lut: list[int] | None) -> np.ndarray:
    """op 0..1 float (NaN kept) -> 0..255 float via the 256-entry curve."""
    v = np.clip(np.nan_to_num(op, nan=0) * 255, 0, 255)
    if lut:
        out = np.interp(v, np.arange(256), np.asarray(lut, np.float32)).astype(np.float32)
    else:
        out = v.astype(np.float32)
    out[np.isnan(op)] = np.nan
    return out


def fit_lut(comp_raw: np.ndarray, primary: np.ndarray, old: list[int] | None) -> tuple[list[int], dict]:
    """Quantile-map the composite's raw opacity (0..1, 2048 grid) onto the
    primary's opacity (0..255, same grid) between FIT_LAT S and N."""
    h = comp_raw.shape[0]
    lat = 90 - (np.arange(h) + 0.5) * 180 / h
    band = np.abs(lat) <= FIT_LAT
    c = comp_raw[band]
    p = primary[band].astype(np.float32)
    ok = np.isfinite(c)
    c, p = c[ok] * 255, p[ok]
    q = np.linspace(0, 100, 201)
    cq, pq = np.percentile(c, q), np.percentile(p, q)
    cq = np.maximum.accumulate(cq + np.arange(len(cq)) * 1e-6)       # strictly increasing for interp
    new = np.interp(np.arange(256), cq, pq)
    if old:
        new = LUT_EMA * new + (1 - LUT_EMA) * np.asarray(old, np.float64)
    new = np.maximum.accumulate(np.clip(new, 0, 255))
    stats = {"comp_raw_mean": round(float(c.mean() / 255), 4), "primary_mean": round(float(p.mean() / 255), 4)}
    return [int(round(x)) for x in new], stats
