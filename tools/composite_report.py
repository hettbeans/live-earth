"""Write docs/composite-report.md from the public feed (no keys needed).

  python -m tools.composite_report                 # last 24 h of hourly runs
  python -m tools.composite_report --hours 36

Reads state.json (history, tone curve) and the newest primary image plus the
composite closest to it in time, then saves side-by-side crops (primary left,
composite right) per satellite, both poles and the two seam areas.
"""
from __future__ import annotations

import argparse
import io
import json
import urllib.request
from datetime import timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from pipeline.clouds import encode
from pipeline.common import feed
from pipeline.composite import sources
from pipeline.composite.build import LON0

ROOT = Path(__file__).resolve().parent.parent
OUT_MD = ROOT / "docs" / "composite-report.md"
IMG_DIR = ROOT / "docs" / "composite-report"
NAMES = {"goes19": "GOES-19", "goes18": "GOES-18", "himawari9": "Himawari-9",
         "meteosat12": "Meteosat-12", "meteosat9": "Meteosat-9"}

# (file, title, lat_s, lat_n, lon_w, lon_e); lon_e < lon_w wraps the antimeridian
REGIONS = [
    ("goes19", "GOES-19: Caribbean and South America", -30, 30, -95, -45),
    ("goes18", "GOES-18: eastern Pacific", -10, 40, -160, -110),
    ("himawari9", "Himawari-9: western Pacific and Australia", -40, 20, 110, 170),
    ("meteosat12", "Meteosat-12: Africa and the Atlantic", -20, 40, -20, 40),
    ("meteosat9", "Meteosat-9: Indian Ocean", -30, 25, 50, 95),
    ("seam-indian", "Seams over the Indian Ocean: Meteosat-12 | Meteosat-9 | Himawari-9", -50, 50, 5, 115),
    ("seam-pacific", "Seam over the Pacific: Himawari-9 | GOES-18", -50, 50, 150, -150),
]


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "marble-report/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def seams() -> list[float]:
    """Longitudes where neighbouring satellites weigh the same (midpoints of sub-points)."""
    lons = sorted(LON0.values())
    out = [(a + b) / 2 for a, b in zip(lons, lons[1:])]
    out.append(((lons[-1] + lons[0] + 360) / 2 + 180) % 360 - 180)
    return out


def crop(img: np.ndarray, s: float, n: float, w: float, e: float) -> np.ndarray:
    h, wd = img.shape
    r0, r1 = int((90 - n) / 180 * h), int((90 - s) / 180 * h)
    span = (e - w) % 360 or 360
    c0 = int((w + 180) / 360 * wd)
    cols = (c0 + np.arange(int(span / 360 * wd))) % wd
    return img[r0:r1][:, cols]


def polar(img: np.ndarray, north: bool, edge_lat: float = 55, size: int = 900) -> np.ndarray:
    """Azimuthal equidistant view of a pole out to edge_lat."""
    h, w = img.shape
    y, x = np.mgrid[0:size, 0:size]
    u, v = (x + 0.5) / size * 2 - 1, (y + 0.5) / size * 2 - 1
    r = np.hypot(u, v)
    lat = 90 - r * (90 - edge_lat) if north else -90 + r * (90 - edge_lat)
    lon = np.degrees(np.arctan2(u, -v if north else v))
    rows = np.clip(((90 - lat) / 180 * h).astype(int), 0, h - 1)
    cols = (((lon + 180) / 360 * w).astype(int)) % w
    out = img[rows, cols]
    out[r > 1] = 0
    return out


def pair(p: np.ndarray, c: np.ndarray, marks: list[int] | None = None, max_w: int = 1600) -> Image.Image:
    gap = 8
    im = Image.new("L", (p.shape[1] * 2 + gap, p.shape[0]), 40)
    im.paste(Image.fromarray(p), (0, 0))
    im.paste(Image.fromarray(c), (p.shape[1] + gap, 0))
    d = ImageDraw.Draw(im)
    for x in marks or []:          # seam ticks on the composite half
        x += p.shape[1] + gap
        d.line([(x, 0), (x, 14)], fill=255, width=2)
        d.line([(x, im.height - 15), (x, im.height)], fill=255, width=2)
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    return im.convert("RGB")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, default=24)
    ap.add_argument("--feed", default=feed.BASE_URL)
    args = ap.parse_args()
    base = args.feed.rstrip("/") + "/"
    st = json.loads(get(base + "state.json"))
    hist = st.get("history", [])
    end = feed.parse_iso(hist[-1]["run_at"]) if hist else feed.now()
    rows = [h for h in hist if feed.parse_iso(h["run_at"]) > end - timedelta(hours=args.hours)]

    # --- snapshots: newest primary and the composite closest to it in time
    p_rec = st["primary"]
    p_t = feed.parse_iso(p_rec["observed_at"])
    cands = {}
    for h in hist:
        c = h.get("composite") or {}
        if c.get("set") and c.get("status") == "ok":
            cands[c["set"]] = feed.parse_iso(c["observed_at"])
    c_set = min(cands, key=lambda k: abs(cands[k] - p_t)) if cands else st["composite"]["set"]
    c_t = cands.get(c_set, feed.parse_iso(st["composite"]["observed_at"]))
    p_img = encode.decode_grey(get(base + p_rec["files"]["8192"]))
    c_img = encode.decode_grey(get(base + f"compare/{c_set}-8192.webp"))
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    snaps = []
    for key, title, s, n, w, e in REGIONS:
        a, b = crop(p_img, s, n, w, e), crop(c_img, s, n, w, e)
        span = (e - w) % 360 or 360
        marks = [int(((lon - w) % 360) / span * a.shape[1]) for lon in seams() if ((lon - w) % 360) < span]
        pair(a, b, marks).save(IMG_DIR / f"{key}.jpg", quality=85)
        snaps.append((key, title))
    for key, north in (("pole-north", True), ("pole-south", False)):
        pair(polar(p_img, north), polar(c_img, north)).save(IMG_DIR / f"{key}.jpg", quality=85)
        snaps.append((key, f"{'North' if north else 'South'} pole (to {55}°)"))
    p2, c2 = p_img[::4, ::4], c_img[::4, ::4]
    pair(p2, c2, max_w=2048).save(IMG_DIR / "globe.jpg", quality=80)

    # --- statistics
    def num(x):
        return x if isinstance(x, (int, float)) else None
    pub = [r["published"] for r in rows]
    comp_ok = [r for r in rows if (r.get("composite") or {}).get("status") == "ok"]
    comp_rej = [r for r in rows if (r.get("composite") or {}).get("status") == "rejected"]
    diffs = [r["composite"]["fraction"] - r["primary"]["fraction"] for r in rows
             if num((r.get("composite") or {}).get("fraction")) is not None and num(r["primary"].get("fraction")) is not None
             and r["composite"].get("status") == "ok"]
    failed = [r for r in rows if r.get("errors")]
    lut = st.get("composite_lut", {})

    L = ["# Composite cloud source — comparison report", "",
         f"Generated {feed.iso(feed.now())} from `{base}state.json`, covering {len(rows)} hourly runs "
         f"({rows[0]['run_at'] if rows else '–'} to {rows[-1]['run_at'] if rows else '–'}).", "",
         "## Summary", "",
         f"- Runs: {len(rows)}; failed runs: {len(failed)}.",
         f"- Published: matteason {pub.count('matteason')}, composite {pub.count('composite')}, stale {pub.count('stale')}.",
         f"- Composite accepted {len(comp_ok)}, rejected {len(comp_rej)}.",
         (f"- Cloud fraction, composite minus primary: mean {np.mean(diffs):+.3f}, mean absolute {np.mean(np.abs(diffs)):.3f}, "
          f"range {min(diffs):+.3f} to {max(diffs):+.3f}. The primary updates every 3 h, so part of the difference is time."
          if diffs else "- No hours with both fractions."),
         f"- Tone curve last fitted {lut.get('fitted_at', '–')} against primary {lut.get('primary_set', '–')} "
         f"(raw composite mean {lut.get('comp_raw_mean', '–')}, primary mean {lut.get('primary_mean', '–')}).", "",
         "## Meteosat calibration (EUMETView greyscale → brightness temperature)", "",
         "The WMS serves styled 8-bit grey (cold = bright). Fitted by quantile matching against the overlapping "
         "GOES-19 / Himawari-9 band-13 temperatures (`tools/calibrate_meteosat.py`, 2026-12-08 09:00 UTC):", "",
         "| Layer | Satellite | BT (K) |", "|---|---|---|"]
    for name, (a0, a1) in sources.CALIB.items():
        L.append(f"| `{sources.METEOSAT[name][0]}` | {NAMES[name]} | {a0:.3f} {a1:+.5f} × grey |")
    L += ["", "## Hourly runs", "",
          "| Run (UTC) | Published | Primary obs | Primary frac | Composite obs | Composite frac | Diff | Composite status / notes |",
          "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        p, c = r["primary"], r.get("composite") or {}
        pf, cf = num(p.get("fraction")), num(c.get("fraction")) if c.get("status") == "ok" else None
        notes = c.get("status") or "–"
        if c.get("reasons"):
            notes += ": " + "; ".join(c["reasons"])
        miss = [NAMES.get(n, n) for n, t in (c.get("sats") or {}).items() if not t]
        if miss:
            notes += f" (missing {', '.join(miss)})"
        if r.get("errors"):
            notes += " **error:** " + "; ".join(r["errors"])
        L.append(f"| {r['run_at'][5:16].replace('T', ' ')} | {r['published']} | {(p.get('observed_at') or '–')[5:16].replace('T', ' ')} | "
                 f"{pf if pf is not None else '–'} | {(c.get('observed_at') or '–')[5:16].replace('T', ' ')} | "
                 f"{cf if cf is not None else '–'} | {f'{cf - pf:+.3f}' if pf is not None and cf is not None else '–'} | "
                 f"{notes.replace('|', '/')} |")
    L += ["", "## Side by side", "",
          f"Primary {p_rec['set']} (observed {p_rec['observed_at']}) on the left; composite {c_set} "
          f"(observed {feed.iso(c_t)}) on the right. Ticks on the composite mark where neighbouring satellites "
          "weigh equally (the middle of each blend zone).", "",
          "![Whole map](composite-report/globe.jpg)", ""]
    for key, title in snaps:
        L += [f"### {title}", "", f"![{title}](composite-report/{key}.jpg)", ""]
    OUT_MD.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_MD} ({len(rows)} runs)")


if __name__ == "__main__":
    main()
