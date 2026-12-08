"""Geometry: the output grid, geostationary projection, viewing angles.

Output grid: equirectangular, W x W/2, pixel centres at
lon = -180 + (i + 0.5) * 360 / W, lat = 90 - (j + 0.5) * 180 / H.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

A = 6378137.0                 # GRS80 semi-major (m)
B = 6356752.31414             # semi-minor (m)
R_EARTH = 6371000.0
R_GEO = 42164160.0            # geostationary orbit radius (m)
MAX_ARC_DEG = 75.0            # drop pixels beyond this great-circle angle from the sub-point
FEATHER_START_DEG = 62.0      # weights fade to zero between here and MAX_ARC_DEG


def grid(w: int, rows: slice | None = None) -> tuple[np.ndarray, np.ndarray]:
    """1-D lat (rows) and lon (cols) of pixel centres, in degrees, float64."""
    h = w // 2
    lat = 90 - (np.arange(h) + 0.5) * 180 / h
    lon = -180 + (np.arange(w) + 0.5) * 360 / w
    return (lat[rows] if rows is not None else lat), lon


def lon_window(lon0: float, w: int, half_width_deg: float = MAX_ARC_DEG + 1) -> np.ndarray:
    """Column indices within +-half_width of lon0 (wrapping)."""
    _, lon = grid(w)
    d = (lon - lon0 + 180) % 360 - 180
    return np.nonzero(np.abs(d) <= half_width_deg)[0]


def arc_deg(lat: np.ndarray, lon: np.ndarray, lon0: float) -> np.ndarray:
    """Great-circle angle (deg) between points and the sub-satellite point (0, lon0)."""
    c = np.cos(np.radians(lat)) * np.cos(np.radians(lon - lon0))
    return np.degrees(np.arccos(np.clip(c, -1, 1)))


def weight(arc: np.ndarray, power: float = 3.0) -> np.ndarray:
    """Blend weight: cos(satellite zenith)^power, faded to zero by MAX_ARC_DEG.
    The power favours the satellite that looks most directly at a pixel, which
    keeps overlaps sharp (less double-imaging from parallax and time offsets)."""
    g = np.radians(arc)
    zen = np.arctan2(np.sin(g), np.cos(g) - R_EARTH / R_GEO)
    w = np.clip(np.cos(zen), 0, 1) ** power
    t = np.clip((MAX_ARC_DEG - arc) / (MAX_ARC_DEG - FEATHER_START_DEG), 0, 1)
    return (w * t * t * (3 - 2 * t)).astype(np.float32)


@dataclass
class Geos:
    """Geostationary fixed grid (CF 'geostationary' grid mapping)."""
    lon0: float
    height: float                 # perspective_point_height (m above the ellipsoid)
    sweep: str                    # "x" (GOES) or "y" (Himawari, Meteosat)
    a: float = A
    b: float = B

    def scan_angles(self, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """lat/lon (deg, broadcastable) -> (x, y) scan angles in radians and a visibility mask.
        GOES-R PUG L1b vol. 3, section 5.1.2.8.1 (inverse fixed-grid navigation)."""
        a, b = self.a, self.b
        hh = self.height + a
        phi = np.radians(lat)
        lam = np.radians(lon - self.lon0)
        e2 = 1 - (b * b) / (a * a)
        phic = np.arctan((b * b) / (a * a) * np.tan(phi))
        cosc = np.cos(phic)
        rc = b / np.sqrt(1 - e2 * cosc * cosc)
        sx = hh - rc * cosc * np.cos(lam)
        sy = -rc * cosc * np.sin(lam)
        sz = rc * np.sin(phic)
        visible = hh * (hh - sx) > sy * sy + (a * a) / (b * b) * sz * sz
        if self.sweep == "x":
            x = np.arcsin(-sy / np.sqrt(sx * sx + sy * sy + sz * sz))
            y = np.arctan(sz / sx)
        else:
            x = np.arctan(-sy / sx)
            y = np.arcsin(sz / np.sqrt(sx * sx + sy * sy + sz * sz))
        return x, y, visible
