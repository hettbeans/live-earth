"""Cleanup applied to accepted cloud maps.

* poles: the source mirrors the image above ~67 deg. From |60| to |72| deg we
  cross-fade to a blurred, low-contrast copy; above |72| only that soft field
  remains, and it relaxes to the ring mean toward the pole so there is no
  pinch point. No edge anywhere.
* seams: horizontal banding (row-to-row jumps far above the local median),
  found per 11.25-deg longitude tile, blended with the previous good image.
* small defects: streak/hole regions under the reject size, filled from the
  previous good image with a feathered mask.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from . import checks

POLE_START, POLE_FULL = 60.0, 72.0
POLE_RING_START, POLE_RING_FULL = 72.0, 88.0
SOFT_W = 1024                 # soft field is built at 1024x512
SOFT_BLUR = 5                 # px at 1024 wide (~1.8 deg sigma)
SOFT_CONTRAST = 0.5

SEAM_PAD = 2                  # analysis rows either side of a seam to blend
FEATHER_DEG = 1.0


def _smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def _lat(h: int) -> np.ndarray:
    return 90 - (np.arange(h) + 0.5) * 180 / h


def _wrap_blur(img: Image.Image, radius: float) -> Image.Image:
    """Gaussian blur that wraps across the antimeridian."""
    w, h = img.size
    pad = int(radius * 4) + 1
    a = np.asarray(img)
    a = np.concatenate([a[:, -pad:], a, a[:, :pad]], 1)
    b = Image.fromarray(a).filter(ImageFilter.GaussianBlur(radius))
    return b.crop((pad, 0, pad + w, h))


def soft_field(op: np.ndarray) -> np.ndarray:
    """Blurred, low-contrast float32 copy (0-255) at the size of `op`."""
    h, w = op.shape
    small = Image.fromarray(op).resize((SOFT_W, SOFT_W // 2), Image.BOX)
    f = np.asarray(_wrap_blur(small, SOFT_BLUR), np.float32)
    ring = f.mean(1, keepdims=True)
    f = ring + (f - ring) * SOFT_CONTRAST
    # relax to the ring mean toward the pole (no pinch at the singularity)
    lat = np.abs(_lat(f.shape[0]))[:, None]
    k = _smoothstep(POLE_RING_START, POLE_RING_FULL, lat).astype(np.float32)
    f = f * (1 - k) + ring * k
    big = Image.fromarray(np.ascontiguousarray(f, np.float32)).resize((w, h), Image.BICUBIC)
    return np.asarray(big, np.float32)


def fix_poles(op: np.ndarray) -> np.ndarray:
    h, _ = op.shape
    wgt = _smoothstep(POLE_START, POLE_FULL, np.abs(_lat(h)))[:, None].astype(np.float32)
    rows = np.nonzero(wgt[:, 0] > 0)[0]
    out = op.astype(np.float32)
    soft = soft_field(op)
    out[rows] = out[rows] * (1 - wgt[rows]) + soft[rows] * wgt[rows]
    return out


def grow_rows(m: np.ndarray, pad: int = SEAM_PAD) -> np.ndarray:
    """Widen a seam mask by `pad` rows either side."""
    out = m.copy()
    for k in range(1, pad + 1):
        out[k:] |= m[:-k]
        out[:-k] |= m[k:]
    return out


def region_mask(regions: list[checks.Region]) -> np.ndarray:
    m = np.zeros((checks.AH, checks.AW), bool)
    pad = FEATHER_DEG
    for r in regions:
        y0 = int(max((90 - r.lat1 - pad) / checks.DEG, 0))
        y1 = int(min((90 - r.lat0 + pad) / checks.DEG, checks.AH))
        x0 = int((r.lon0 + 180 - pad) / checks.DEG)
        x1 = int((r.lon1 + 180 + pad) / checks.DEG)
        xs = np.arange(x0, x1) % checks.AW
        m[y0:y1, xs] = True
    return m


def feather(mask: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Analysis-grid boolean -> float32 0..1 weight at `size` (w, h), soft edges."""
    if not mask.any():
        return np.zeros((size[1], size[0]), np.float32)
    rad = FEATHER_DEG / checks.DEG / 2
    img = _wrap_blur(Image.fromarray(mask.astype(np.uint8) * 255), rad)
    m = np.maximum(np.asarray(img, np.float32) / 255, mask)   # keep the core fully covered
    return np.asarray(Image.fromarray(np.ascontiguousarray(m, np.float32)).resize(size, Image.BILINEAR), np.float32)


def clean(op: np.ndarray, prev: np.ndarray | None, res: checks.Result) -> tuple[np.ndarray, dict]:
    """Returns (cleaned uint8 map, stats). `prev` is the last good map (same size) or None."""
    small_regions = res.small_regions
    seams = res.seams if res.seams is not None else np.zeros((checks.AH, checks.AW), bool)
    patch = grow_rows(seams) | region_mask(small_regions)
    stats = {
        "seam_rows": int(seams.sum() // checks.SEAM_TILE),
        "small_regions": len(small_regions),
        "patched_pct": round(float(patch.mean() * 100), 3),
        "patched_from_prev": False,
    }
    out = op.astype(np.float32)
    if patch.any() and prev is not None and prev.shape == op.shape:
        w = feather(patch, (op.shape[1], op.shape[0]))
        rows = np.nonzero(w.max(1) > 0)[0]
        out[rows] = out[rows] * (1 - w[rows]) + prev[rows].astype(np.float32) * w[rows]
        stats["patched_from_prev"] = True
    out = fix_poles(np.clip(out, 0, 255).astype(np.uint8))
    return np.clip(out + 0.5, 0, 255).astype(np.uint8), stats
