"""Fetch the live cloud map and work out when it was observed."""
from __future__ import annotations

import io
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import numpy as np
from PIL import Image

log = logging.getLogger(__name__)

URL = "https://clouds.matteason.co.uk/images/8192x4096/clouds-alpha.png"
# The source is built from this EUMETSAT layer; its WMS "time" default is the
# newest 3-hourly slot. Used only when the image has no Last-Modified header.
EUMETSAT_CAPS = ("https://view.eumetsat.int/geoserver/mumi/worldcloudmap_ir108/ows"
                 "?service=WMS&request=GetCapabilities&version=1.3.0")
UA = "clouds-fetch/1.0"
TIMEOUT = 120


@dataclass
class Fetched:
    status: int                  # 200 or 304
    body: bytes = b""
    etag: str | None = None
    last_modified: str | None = None
    fetched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def fetch(etag: str | None, last_modified: str | None) -> Fetched:
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    if etag:
        req.add_header("If-None-Match", etag)
    if last_modified:
        req.add_header("If-Modified-Since", last_modified)
    now = datetime.now(timezone.utc)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            body = r.read()
            n = r.headers.get("Content-Length")
            if n is not None and int(n) != len(body):
                raise IOError(f"short read: {len(body)} of {n} bytes")
            return Fetched(200, body, r.headers.get("ETag"), r.headers.get("Last-Modified"), now)
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return Fetched(304, etag=etag, last_modified=last_modified, fetched_at=now)
        raise


def floor_3h(t: datetime) -> datetime:
    return t.replace(hour=t.hour - t.hour % 3, minute=0, second=0, microsecond=0)


def eumetsat_latest() -> datetime | None:
    try:
        req = urllib.request.Request(EUMETSAT_CAPS, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            xml = r.read(4_000_000).decode("utf-8", "replace")
        m = re.search(r'<Dimension name="time" default="([^"]+)"', xml)
        return datetime.fromisoformat(m[1].replace("Z", "+00:00")) if m else None
    except Exception as e:  # noqa: BLE001 - best effort only
        log.warning("EUMETSAT capabilities lookup failed: %s", e)
        return None


def observed_at(f: Fetched) -> tuple[datetime, str]:
    """(observed_at, how). Last-Modified if present, else EUMETSAT's newest
    slot, else fetch time rounded down to the 3-hour slot."""
    if f.last_modified:
        return parsedate_to_datetime(f.last_modified).astimezone(timezone.utc), "Last-Modified"
    t = eumetsat_latest()
    if t and f.fetched_at - timedelta(hours=9) <= t <= f.fetched_at:
        log.info("No Last-Modified; observed_at from EUMETSAT newest slot %s", t.isoformat())
        return t, "EUMETSAT newest slot"
    t = floor_3h(f.fetched_at)
    log.warning("No Last-Modified and no EUMETSAT time; using fetch time rounded down: %s", t.isoformat())
    return t, "fetch time rounded down to 3 h"


def opacity_from_png(data: bytes) -> np.ndarray:
    """Alpha channel of the cloud PNG as uint8 HxW (brightness = cloud opacity)."""
    im = Image.open(io.BytesIO(data))
    if "A" not in im.getbands():
        raise ValueError(f"cloud PNG has no alpha channel (mode {im.mode})")
    return np.asarray(im.getchannel("A"), np.uint8)
