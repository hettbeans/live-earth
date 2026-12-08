"""Clear-sky background: the warmest brightness temperature seen per pixel.

Kept at 2048x1024 in the feed's state folder, as 8-bit PNGs:
  state/bg/b<bin>-s<slot>.png
  bin  = UTC hour // 3   (8 bins). A pixel's local time is fixed for a given
         UTC hour, so this is a per-local-time-of-day background: desert
         nights are compared with desert nights, not with afternoon heat.
  slot = day number % 5  (ring of 5 days; a slot is overwritten when its
         day comes round again, so nothing is ever deleted).
Each slot holds the warmest value seen in that bin on that day; the
background is the max over the slots no older than 5 days.

Encoding: v = round((BT - 170) * 1.5), 1..255 (0 = no data) -> 170.7..340 K.
"""
from __future__ import annotations

import io
import logging
from datetime import date, datetime, timedelta

import numpy as np
from PIL import Image, ImageFilter

log = logging.getLogger(__name__)

BG_W, BG_H = 2048, 1024
BINS_H = 3
DAYS = 5
LOCAL_MAX_PX = 15            # ~2.6 deg window for the warm-neighbour fallback
LOCAL_MARGIN = 3.0           # K


def encode(bt: np.ndarray) -> np.ndarray:
    v = np.rint((bt - 170.0) * 1.5)
    v = np.clip(np.nan_to_num(v, nan=0), 0, 255).astype(np.uint8)
    v[np.isfinite(bt) & (v == 0)] = 1
    return v


def decode(v: np.ndarray) -> np.ndarray:
    out = 170.0 + v.astype(np.float32) / 1.5
    out[v == 0] = np.nan
    return out


def downsample(bt: np.ndarray) -> np.ndarray:
    """NaN-aware block mean to 2048x1024."""
    h, w = bt.shape
    k = w // BG_W
    if k == 1:
        return bt
    blk = bt.reshape(BG_H, k, BG_W, k)
    with np.errstate(invalid="ignore"):
        return np.nanmean(blk, axis=(1, 3)).astype(np.float32)


def key(t: datetime) -> tuple[int, int, str]:
    b = t.hour // BINS_H
    s = t.date().toordinal() % DAYS
    return b, s, f"state/bg/b{b}-s{s}.png"


class Background:
    """Load/update the background through a Remote (or a local dir for tests)."""

    def __init__(self, store, meta: dict):
        self.store = store           # object with read(rel)->bytes|None and write(rel, bytes)
        self.meta = meta             # {"b3-s1": "2026-12-08", ...}

    def _load(self, rel: str) -> np.ndarray | None:
        b = self.store.read(rel)
        return np.asarray(Image.open(io.BytesIO(b)), np.uint8) if b else None

    def current(self, t: datetime) -> np.ndarray:
        """Background BT (2048x1024, NaN where never seen) for time t."""
        b, _, _ = key(t)
        best = np.zeros((BG_H, BG_W), np.uint8)
        used = 0
        for s in range(DAYS):
            tag = f"b{b}-s{s}"
            d = self.meta.get(tag)
            if not d or t.date() - date.fromisoformat(d) > timedelta(days=DAYS - 1):
                continue
            v = self._load(f"state/bg/{tag}.png")
            if v is not None and v.shape == best.shape:
                np.maximum(best, v, out=best)
                used += 1
        log.info("Background bin %d: %d day slots", b, used)
        return decode(best)

    def update(self, t: datetime, bt_small: np.ndarray) -> None:
        b, s, rel = key(t)
        tag = f"b{b}-s{s}"
        today = t.date().isoformat()
        cur = self._load(rel) if self.meta.get(tag) == today else None
        new = encode(bt_small)
        if cur is not None and cur.shape == new.shape:
            new = np.maximum(cur, new)
        buf = io.BytesIO()
        Image.fromarray(new).save(buf, "PNG", optimize=True)
        self.store.write(rel, buf.getvalue())
        self.meta[tag] = today


def effective(stored: np.ndarray, bt_small: np.ndarray) -> np.ndarray:
    """Background used for opacity: stored warmest, the current value itself,
    and the warmest neighbour within ~2.6 deg (minus a margin), whichever is
    warmest. The neighbour term gives a sensible start before 5 days of
    history exist; with history it rarely wins."""
    enc = encode(bt_small)
    loc = Image.fromarray(enc).filter(ImageFilter.MaxFilter(LOCAL_MAX_PX))
    loc = np.asarray(loc.filter(ImageFilter.GaussianBlur(LOCAL_MAX_PX / 2)), np.uint8)   # no square plateaus
    loc = decode(loc) - LOCAL_MARGIN
    with np.errstate(invalid="ignore"):
        out = np.fmax(np.fmax(stored, bt_small), loc)
    return out.astype(np.float32)
