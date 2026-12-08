"""Quality checks for a cloud-opacity map.

All analysis runs on a 2048x1024 box-downsample of the 8192x4096 map
(0.176 deg per pixel), so the archive test (2K frames) and the live job
see the same numbers.

Two defect kinds are found in the source (tuned on Nov-Dec 2026 archive):
  * streaks: missing satellite data smeared sideways into horizontal bands.
    Each 8x8 block is tested for strong vertical change with almost no
    horizontal change. Natural cloud is close to isotropic.
  * holes: near-zero rectangles with hard straight edges. Warm deserts are
    also exactly zero, so zeros alone mean nothing; a hole needs straight
    hard edges on the zero side. Natural edges never ran past 10 px (1.8 deg).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image

AW, AH = 2048, 1024          # analysis grid
DEG = 180.0 / AH             # degrees per analysis pixel
B = 8                        # block size for streak test (1.4 deg)
BAND_LAT = 60.0              # checks run between 60S and 60N

# Streak block test (0-255 units, mean abs gradient inside a block)
STREAK_GY_MIN = 4.0
STREAK_RATIO = 0.2           # gx < ratio * gy
# Hole edge test
ZERO_MAX = 3                 # alpha <= this counts as "zero"
EDGE_JUMP = 40               # hard edge: neighbour at least this much brighter
EDGE_MIN_PX = 9              # straight edge >= 1.6 deg counts as a hole edge

# Reject thresholds
REJECT_DEG = 3.0             # hole whose bbox is >= 3 x 3 deg
REJECT_STREAK_DEG2 = 100.0   # total streak area; smaller streaks are patched
REJECT_SEAM_ROWS = 20        # seam tile-rows (good frames have at most 2)
# Seam test: a row whose jump clearly exceeds the jumps of the rows either
# side of it, across most of an 11.25-deg tile. Natural texture never does this.
SEAM_TILE = 64
SEAM_EXCESS = 10.0
FRACTION_RANGE = (0.25, 0.85)
FRACTION_MAX_JUMP = 0.15
MAX_AGE_H = 6.0


@dataclass
class Region:
    kind: str                # "streak" | "hole"
    lat0: float
    lat1: float
    lon0: float
    lon1: float
    blocks: int = 0

    @property
    def h_deg(self) -> float:
        return self.lat1 - self.lat0

    @property
    def w_deg(self) -> float:
        return self.lon1 - self.lon0

    @property
    def area_deg2(self) -> float:
        return self.blocks * (B * DEG) ** 2 if self.kind == "streak" else self.h_deg * self.w_deg

    def big(self) -> bool:
        if self.kind == "streak":
            return self.area_deg2 >= REJECT_STREAK_DEG2
        return self.h_deg >= REJECT_DEG and self.w_deg >= REJECT_DEG

    def __str__(self) -> str:
        ns = lambda v: f"{abs(v):.0f}{'N' if v >= 0 else 'S'}"
        ew = lambda v: (lambda w: f"{abs(w):.0f}{'E' if w >= 0 else 'W'}")((v + 180) % 360 - 180)
        size = (f"{self.area_deg2:.0f} sq deg within {self.h_deg:.0f}x{self.w_deg:.0f} deg"
                if self.kind == "streak" else f"{self.h_deg:.1f}x{self.w_deg:.1f} deg")
        return (f"{self.kind} {size} at "
                f"{ns(self.lat1)}-{ns(self.lat0)}, {ew(self.lon0)}-{ew(self.lon1)}")


@dataclass
class Result:
    fraction: float
    regions: list[Region] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    seams: np.ndarray | None = None      # analysis-grid bool mask of seam rows

    @property
    def ok(self) -> bool:
        return not self.reasons

    @property
    def small_regions(self) -> list[Region]:
        """Defects to patch from the previous good image."""
        return [r for r in self.regions if r.kind == "streak" or not r.big()]


def analysis_grid(op: np.ndarray) -> np.ndarray:
    """uint8 HxW opacity -> uint8 1024x2048."""
    if op.shape == (AH, AW):
        return op
    return np.asarray(Image.fromarray(op).resize((AW, AH), Image.BOX))


def band_rows(h: int = AH) -> tuple[int, int]:
    r = int(round((90 - BAND_LAT) / 180 * h))
    return r, h - r


def cloud_fraction(a: np.ndarray) -> float:
    r0, r1 = band_rows(a.shape[0])
    return float(a[r0:r1].mean() / 255.0)


def _components(mask: np.ndarray) -> list[np.ndarray]:
    """8-connected components of a small boolean grid -> list of (N,2) index arrays."""
    seen = np.zeros_like(mask, bool)
    h, w = mask.shape
    out = []
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        stack = [(y0, x0)]
        seen[y0, x0] = True
        pts = []
        while stack:
            y, x = stack.pop()
            pts.append((y, x))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    yy, xx = y + dy, (x + dx) % w      # wrap at the antimeridian
                    if 0 <= yy < h and mask[yy, xx] and not seen[yy, xx]:
                        seen[yy, xx] = True
                        stack.append((yy, xx))
        out.append(np.array(pts))
    return out


def _region(kind: str, ys: np.ndarray, xs: np.ndarray, px: float, n: int, ncols: int) -> Region:
    """Bounding box in degrees; ys/xs in cells of `px` degrees. Wrap-aware:
    a region crossing the antimeridian gets lon1 > 180."""
    lat1 = 90 - ys.min() * px
    lat0 = 90 - (ys.max() + 1) * px
    cols = np.unique(xs)
    gaps = np.diff(np.concatenate([cols, [cols[0] + ncols]]))
    k = int(gaps.argmax())                     # largest empty stretch ends the region
    start = cols[(k + 1) % len(cols)]
    width = ncols - gaps[k] + 1
    lon0 = -180 + start * px
    return Region(kind, lat0, lat1, lon0, lon0 + width * px, n)


def streak_mask(a: np.ndarray) -> np.ndarray:
    """Boolean (AH/B, AW/B) grid of streaky blocks inside the check band."""
    f = a.astype(np.float32)
    gx = np.abs(np.diff(f, axis=1, append=f[:, :1]))
    gy = np.abs(np.diff(f, axis=0, append=f[-1:]))
    hb, wb = AH // B, AW // B
    gx = gx.reshape(hb, B, wb, B).mean((1, 3))
    gy = gy.reshape(hb, B, wb, B).mean((1, 3))
    m = (gy > STREAK_GY_MIN) & (gx < STREAK_RATIO * gy)
    r0, r1 = band_rows(hb)
    m[:r0] = False
    m[r1:] = False
    return m


def streak_regions(a: np.ndarray) -> list[Region]:
    m = streak_mask(a)
    regs = []
    for pts in _components(m):
        if len(pts) < 3:          # isolated blocks are natural texture
            continue
        regs.append(_region("streak", pts[:, 0], pts[:, 1], B * DEG, len(pts), AW // B))
    return regs


def _edge_runs(edge: np.ndarray, min_len: int) -> list[tuple[int, int, int]]:
    """Runs of True along axis 1 with length >= min_len -> (row, start, end)."""
    out = []
    for i in np.nonzero(edge.any(1))[0]:
        d = np.diff(np.concatenate(([0], edge[i].view(np.int8), [0])))
        s = np.flatnonzero(d == 1)
        e = np.flatnonzero(d == -1)
        for a, b in zip(s, e):
            if b - a >= min_len:
                out.append((int(i), int(a), int(b)))
    return out


def hole_regions(a: np.ndarray) -> list[Region]:
    """Near-zero areas bounded by straight hard edges, horizontal and vertical."""
    r0, r1 = band_rows()
    b = a[r0:r1].astype(np.int16)
    z = b <= ZERO_MAX
    # horizontal edges: zero pixel with a much brighter pixel directly above/below
    he = np.zeros_like(z)
    he[1:] |= z[1:] & (b[:-1] - b[1:] >= EDGE_JUMP)
    he[:-1] |= z[:-1] & (b[1:] - b[:-1] >= EDGE_JUMP)
    ve = np.zeros_like(z)
    ve[:, 1:] |= z[:, 1:] & (b[:, :-1] - b[:, 1:] >= EDGE_JUMP)
    ve[:, :-1] |= z[:, :-1] & (b[:, 1:] - b[:, :-1] >= EDGE_JUMP)
    hruns = _edge_runs(he, EDGE_MIN_PX)
    vruns = [(c, s, e) for c, s, e in _edge_runs(ve.T, EDGE_MIN_PX)]
    if not hruns or not vruns:
        return []
    # A hole needs a horizontal and a vertical straight edge that meet (corner).
    regs = []
    for (row, hs, he_) in hruns:
        for (col, vs, ve_) in vruns:
            near_col = hs - 2 <= col <= he_ + 2
            near_row = vs - 2 <= row <= ve_ + 2
            if near_col and near_row:
                ys = np.array([min(row, vs), max(row, ve_ - 1)]) + r0
                xs = np.array([min(hs, col), max(he_ - 1, col)])
                regs.append(_region("hole", ys, xs, DEG, 0, AW))
    return _merge(regs)


def seam_mask(a: np.ndarray) -> np.ndarray:
    """Analysis-grid bool mask: one row x one tile per detected seam."""
    d = np.abs(np.diff(a.astype(np.int16), axis=0)).astype(np.float32)   # d[r]: row r -> r+1
    excess = d[1:-1] - np.maximum(d[:-2], d[2:])                         # vs rows either side
    med = np.median(excess.reshape(excess.shape[0], AW // SEAM_TILE, SEAM_TILE), axis=2)
    r0, r1 = band_rows()
    med[: r0 - 1] = 0
    med[r1 - 1:] = 0
    m = np.zeros(a.shape, bool)
    for r, t in zip(*np.nonzero(med >= SEAM_EXCESS)):
        m[r + 1, t * SEAM_TILE:(t + 1) * SEAM_TILE] = True               # jump sits between r+1 and r+2
    return m


def _merge(regs: list[Region]) -> list[Region]:
    out: list[Region] = []
    for r in sorted(regs, key=lambda r: (r.lat0, r.lon0)):
        for o in out:
            if r.lat0 <= o.lat1 and r.lat1 >= o.lat0 and r.lon0 <= o.lon1 and r.lon1 >= o.lon0:
                o.lat0, o.lat1 = min(o.lat0, r.lat0), max(o.lat1, r.lat1)
                o.lon0, o.lon1 = min(o.lon0, r.lon0), max(o.lon1, r.lon1)
                break
        else:
            out.append(r)
    return out


def check(op: np.ndarray, *, age_h: float | None, prev_fraction: float | None,
          expect_full_size: bool = True, zero_holes: bool = True) -> Result:
    """Run every check. `op` is the uint8 opacity map (8192x4096 in production).
    zero_holes=False skips the zero-edge hole test: the composite has true-zero
    clear sky, and its missing data is caught as coverage gaps when it is built."""
    reasons = []
    if expect_full_size and op.shape != (4096, 8192):
        reasons.append(f"size {op.shape[1]}x{op.shape[0]}, expected 8192x4096")
    a = analysis_grid(op)
    frac = cloud_fraction(a)
    res = Result(frac)
    if age_h is not None and age_h > MAX_AGE_H:
        reasons.append(f"observed_at is {age_h:.1f} h old (max {MAX_AGE_H:.0f} h)")
    lo, hi = FRACTION_RANGE
    if not lo <= frac <= hi:
        reasons.append(f"cloud fraction {frac:.3f} outside {lo}-{hi}")
    if prev_fraction is not None and abs(frac - prev_fraction) > FRACTION_MAX_JUMP:
        reasons.append(f"cloud fraction jumped {prev_fraction:.3f} -> {frac:.3f}")
    res.regions = streak_regions(a) + (hole_regions(a) if zero_holes else [])
    streak_area = sum(r.area_deg2 for r in res.regions if r.kind == "streak")
    if streak_area >= REJECT_STREAK_DEG2:
        big = sorted((r for r in res.regions if r.kind == "streak"), key=lambda r: -r.area_deg2)
        reasons.append(f"streaks cover {streak_area:.0f} sq deg (max {REJECT_STREAK_DEG2:.0f}); "
                       f"largest: {big[0]}")
    for r in res.regions:
        if r.kind == "hole" and r.big():
            reasons.append(str(r))
    res.seams = seam_mask(a)
    n_seams = int(res.seams.sum() // SEAM_TILE)
    if n_seams >= REJECT_SEAM_ROWS:
        reasons.append(f"banding: {n_seams} seam rows (max {REJECT_SEAM_ROWS})")
    res.reasons = reasons
    return res
