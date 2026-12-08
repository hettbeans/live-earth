"""Satellite infrared sources for the composite.

  GOES-19 / GOES-18  ABI L2 CMIPF band 13 (10.3 um), AWS noaa-goes19 / noaa-goes18
  Himawari-9         AHI band 13 (10.4 um) full disk, NOAA ISatSS tiles, AWS noaa-himawari9
  Meteosat-12        FCI IR 10.5 um (HRFI), EUMETView WMS layer mtg_fd:ir105_hrfi
  Meteosat-9 (IODC)  SEVIRI IR 10.8 um, EUMETView WMS layer msg_iodc:ir108

All verified 2026-12-08. Every source returns brightness temperature (K) as
float32 with NaN where there is no data.
"""
from __future__ import annotations

import io
import logging
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import h5py
import numpy as np
from PIL import Image

from . import geo

log = logging.getLogger(__name__)
UA = "clouds-composite/1.0"
MAX_AGE = timedelta(minutes=60)
S3NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"


# ---------------------------------------------------------------- helpers ---
def http_get(url: str, timeout: int = 120, tries: int = 3) -> bytes:
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
    raise IOError(f"GET {url} failed: {last}")


def s3_list(bucket: str, prefix: str, delimiter: str | None = None) -> tuple[list[tuple[str, int]], list[str]]:
    """All keys (with sizes) and common prefixes under `prefix` (handles pagination)."""
    keys, prefixes, token = [], [], None
    while True:
        q = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
        if delimiter:
            q["delimiter"] = delimiter
        if token:
            q["continuation-token"] = token
        root = ET.fromstring(http_get(f"https://{bucket}.s3.amazonaws.com/?" + urllib.parse.urlencode(q)))
        for c in root.iter(S3NS + "Contents"):
            keys.append((c.find(S3NS + "Key").text, int(c.find(S3NS + "Size").text)))
        for p in root.iter(S3NS + "CommonPrefixes"):
            prefixes.append(p.find(S3NS + "Prefix").text)
        if root.find(S3NS + "IsTruncated").text != "true":
            return keys, prefixes
        token = root.find(S3NS + "NextContinuationToken").text


def _stime(key: str) -> datetime:
    m = re.search(r"_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})", key)
    y, doy, hh, mm, ss = map(int, m.groups())
    return datetime(y, 1, 1, hh, mm, ss, tzinfo=timezone.utc) + timedelta(days=doy - 1)


def _scaled(ds) -> np.ndarray:
    """Read a CF-scaled int16 dataset to float32 with NaN fill."""
    raw = ds[()]
    at = ds.attrs
    unsigned = str(at.get("_Unsigned", b"")).lower().find("true") >= 0
    if unsigned:
        raw = raw.astype(np.uint16)
    fill = at.get("_FillValue")
    out = raw.astype(np.float32) * float(at["scale_factor"][0]) + float(at["add_offset"][0])
    if fill is not None:
        fv = np.array(fill).astype(raw.dtype)[0]
        out[raw == fv] = np.nan
    return out


def _coord(ds) -> np.ndarray:
    return ds[()].astype(np.float64) * float(ds.attrs["scale_factor"][0]) + float(ds.attrs["add_offset"][0])


# ---------------------------------------------------------------- products ---
@dataclass
class Scene:
    name: str
    lon0: float
    time: datetime
    bt: np.ndarray                                   # float32, NaN = no data
    geos: geo.Geos | None = None                     # fixed-grid scenes
    x: np.ndarray | None = None                      # scan angle per column (rad)
    y: np.ndarray | None = None                      # scan angle per row (rad)
    bbox: tuple[float, float, float, float] | None = None   # lat-lon scenes: (lat_s, lat_n, lon_w, lon_e)
    meta: dict = field(default_factory=dict)

    def sample(self, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
        """Nearest-neighbour BT at points (lat/lon 2-D, deg). NaN outside."""
        if self.geos is not None:
            x, y, vis = self.geos.scan_angles(lat, lon)
            dx = self.x[1] - self.x[0]
            dy = self.y[1] - self.y[0]
            ci = np.rint((x - self.x[0]) / dx).astype(np.int64)
            ri = np.rint((y - self.y[0]) / dy).astype(np.int64)
        else:
            s, n, w, e = self.bbox
            h, wd = self.bt.shape
            ri = np.floor((n - lat) / (n - s) * h).astype(np.int64)
            ci = np.floor(((lon - w) % 360) / (e - w) * wd).astype(np.int64)
            vis = np.ones(lat.shape, bool)
        ok = vis & (ri >= 0) & (ri < self.bt.shape[0]) & (ci >= 0) & (ci < self.bt.shape[1])
        out = np.full(lat.shape, np.nan, np.float32)
        out[ok] = self.bt[ri[ok], ci[ok]]
        return out


# GOES ---------------------------------------------------------------------
GOES = {"goes19": ("noaa-goes19", -75.2), "goes18": ("noaa-goes18", -137.2)}


def newest_goes(name: str, now: datetime) -> str | None:
    bucket, _ = GOES[name]
    found = []
    for t in (now, now - timedelta(hours=1)):
        keys, _ = s3_list(bucket, f"ABI-L2-CMIPF/{t:%Y}/{t.timetuple().tm_yday:03d}/{t:%H}/")
        found += [k for k, _ in keys if "-M6C13_" in k or "-M7C13_" in k]
    found = [k for k in found if timedelta(0) <= now - _stime(k) <= MAX_AGE]
    return max(found, key=_stime) if found else None


def read_goes(name: str, key: str) -> Scene:
    bucket, lon0 = GOES[name]
    data = http_get(f"https://{bucket}.s3.amazonaws.com/{key}", timeout=300)
    with h5py.File(io.BytesIO(data), "r") as f:
        p = f["goes_imager_projection"].attrs
        g = geo.Geos(float(p["longitude_of_projection_origin"][0]), float(p["perspective_point_height"][0]),
                     p["sweep_angle_axis"].decode() if isinstance(p["sweep_angle_axis"], bytes) else str(p["sweep_angle_axis"]),
                     float(p["semi_major_axis"][0]), float(p["semi_minor_axis"][0]))
        bt = _scaled(f["CMI"])
        x, y = _coord(f["x"]), _coord(f["y"])
    return Scene(name, g.lon0, _stime(key), bt, g, x, y, meta={"key": key})


# Himawari -------------------------------------------------------------------
HIMA_BUCKET = "noaa-himawari9"
HIMA_PRODUCT = "OR_HFD-020-B12-M1C13"
HIMA_TILES = 88
HIMA_N = 5500                       # full-disk pixels at 2 km


def newest_himawari(now: datetime) -> list[str] | None:
    """Keys of the newest complete band-13 full disk no older than MAX_AGE."""
    # Folders are named by scan start (.../YYYY/MM/DD/HHMM/); full-disk scans
    # start every 10 minutes, so only HHM0 folders can hold them.
    cands = []
    for t in {now.date(), (now - MAX_AGE).date()}:
        _, pre = s3_list(HIMA_BUCKET, f"AHI-L2-FLDK-ISatSS/{t:%Y/%m/%d}/", "/")
        for p in pre:
            y, mo, d, hm = p.rstrip("/").split("/")[-4:]
            ft = datetime(int(y), int(mo), int(d), int(hm[:2]), int(hm[2:]), tzinfo=timezone.utc)
            if ft.minute % 10 == 0 and timedelta(0) <= now - ft <= MAX_AGE:
                cands.append((ft, p))
    for _, folder in sorted(cands, reverse=True):
        keys = [k for k, _ in s3_list(HIMA_BUCKET, folder + HIMA_PRODUCT)[0]]
        if len(keys) >= HIMA_TILES:
            return keys
    return None


def read_himawari(keys: list[str]) -> Scene:
    def one(k):
        return http_get(f"https://{HIMA_BUCKET}.s3.amazonaws.com/{k}")
    with ThreadPoolExecutor(16) as ex:
        blobs = list(ex.map(one, keys))
    bt = np.full((HIMA_N, HIMA_N), np.nan, np.float32)
    g = None
    for b in blobs:
        with h5py.File(io.BytesIO(b), "r") as f:
            if g is None:
                p = f["fixedgrid_projection"].attrs
                g = geo.Geos(float(p["longitude_of_projection_origin"][0]), float(p["perspective_point_height"][0]),
                             p["sweep_angle_axis"].decode() if isinstance(p["sweep_angle_axis"], bytes) else str(p["sweep_angle_axis"]),
                             float(p["semi_major"][0]), float(p["semi_minor"][0]))
                # The stored x/y integers are full-disk column/row indices;
                # scale/offset turn them into scan angles (microradians).
                xa, ya = f["x"].attrs, f["y"].attrs
                idx = np.arange(HIMA_N, dtype=np.float64)
                xs = (float(xa["add_offset"][0]) + float(xa["scale_factor"][0]) * idx) * 1e-6
                ys = (float(ya["add_offset"][0]) + float(ya["scale_factor"][0]) * idx) * 1e-6
            c0, r0 = int(f["x"][0]), int(f["y"][0])
            tile = _scaled(f["Sectorized_CMI"])
            bt[r0:r0 + tile.shape[0], c0:c0 + tile.shape[1]] = tile
    return Scene("himawari9", g.lon0, _stime(keys[0]), bt, g, xs, ys, meta={"tiles": len(keys)})


# Meteosat via EUMETView WMS -------------------------------------------------------
WMS = "https://view.eumetsat.int/geoserver/wms"
METEOSAT = {
    # name: (layer, sub-point lon, lat-lon coverage (lat_s, lat_n, lon_w, lon_e))
    "meteosat12": ("mtg_fd:ir105_hrfi", 0.0, (-70.0, 70.0, -70.0, 70.0)),
    "meteosat9": ("msg_iodc:ir108", 45.5, (-77.0, 77.0, -35.5, 118.5)),
}
# Grey value (0-255 as served) -> brightness temperature (K), linear.
# Fitted 2026-12-08 against GOES-19 / Himawari-9 band 13 in the overlap zones
# (see docs/composite-report.md, "Calibration"). Refit with tools/calibrate_meteosat.py.
CALIB = {
    "meteosat12": (304.531, -0.43382),   # vs GOES-19, max quantile residual 1.1 K
    "meteosat9": (300.202, -0.33169),    # vs Himawari-9, max quantile residual 1.6 K
}


def wms_latest(layer: str) -> datetime | None:
    ws, name = layer.split(":")
    xml = http_get(f"https://view.eumetsat.int/geoserver/{ws}/{name}/ows?service=WMS&request=GetCapabilities&version=1.3.0").decode()
    m = re.search(r'<Dimension name="time"[^>]*default="([^"]+)"', xml)
    return datetime.fromisoformat(m[1].replace("Z", "+00:00")) if m else None


def wms_grey(layer: str, t: datetime, lat_s: float, lat_n: float, lon_w: float, lon_e: float,
             width: int, height: int) -> np.ndarray:
    """Grey value (float32, NaN = no data) for a lat-lon box, as served by the WMS."""
    q = {"service": "WMS", "version": "1.3.0", "request": "GetMap", "layers": layer, "styles": "",
         "crs": "EPSG:4326", "bbox": f"{lat_s},{lon_w},{lat_n},{lon_e}",          # WMS 1.3.0: lat,lon order
         "width": str(width), "height": str(height), "format": "image/png",
         "time": t.strftime("%Y-%m-%dT%H:%M:%SZ")}
    im = Image.open(io.BytesIO(http_get(WMS + "?" + urllib.parse.urlencode(q)))).convert("RGBA")
    a = np.asarray(im)
    grey = a[..., 0].astype(np.float32)
    grey[a[..., 3] < 128] = np.nan
    return grey


def read_meteosat(name: str, t: datetime, width: int, tile_px: int = 1024, raw: bool = False) -> Scene:
    """Fetch the satellite's coverage box on the output grid (width = output width)."""
    layer, lon0, (s, n, w, e) = METEOSAT[name]
    deg = 360 / width
    # snap the box to output-grid pixel edges
    c0 = int(np.floor((w + 180) / deg)); c1 = int(np.ceil((e + 180) / deg))
    r0 = int(np.floor((90 - n) / deg)); r1 = int(np.ceil((90 - s) / deg))
    lw, le = -180 + c0 * deg, -180 + c1 * deg
    ln, ls = 90 - r0 * deg, 90 - r1 * deg
    H, W = r1 - r0, c1 - c0
    out = np.full((H, W), np.nan, np.float32)
    jobs = []
    for ty in range(0, H, tile_px):
        for tx in range(0, W, tile_px):
            th, tw = min(tile_px, H - ty), min(tile_px, W - tx)
            jobs.append((ty, tx, th, tw))

    def one(j):
        ty, tx, th, tw = j
        return j, wms_grey(layer, t, ln - (ty + th) * deg, ln - ty * deg, lw + tx * deg, lw + (tx + tw) * deg, tw, th)

    with ThreadPoolExecutor(8) as ex:
        for (ty, tx, th, tw), g in ex.map(one, jobs):
            out[ty:ty + th, tx:tx + tw] = g
    if not raw:
        a, b = CALIB[name]
        out = a + b * out
    return Scene(name, lon0, t, out, bbox=(ls, ln, lw, le), meta={"layer": layer, "grid": (r0, c0)})
