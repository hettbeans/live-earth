"""Greyscale WebP encoding at the feed sizes."""
from __future__ import annotations

import hashlib
import io

import numpy as np
from PIL import Image

WIDTHS = (8192, 4096, 2048)
QUALITY = 85


def encode(op: np.ndarray) -> dict[int, bytes]:
    im = Image.fromarray(op, "L")
    out = {}
    for w in WIDTHS:
        x = im if im.width == w else im.resize((w, w // 2), Image.LANCZOS)
        buf = io.BytesIO()
        # WebP stores luma + chroma; a grey source gives flat chroma, so the
        # file decodes as greyscale (R = G = B) at almost no size cost.
        x.convert("RGB").save(buf, "WEBP", quality=QUALITY, method=5)
        out[w] = buf.getvalue()
    return out


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def decode_grey(b: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(b)).convert("L"), np.uint8)
