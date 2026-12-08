"""Run the cloud checks over archive frames and write a report.

Usage:
  python -m pipeline.clouds.archive_test <frames_dir> <report.md> [--thumbs <dir>]

Frames are the archive's clouds_alpha_YYYYMMDD_HHMM.png files
(github.com/joshuabinswanger/matteason_live-cloud-maps_downloader releases),
either 2K stills from the weekly zips or 8K PNGs from the per-slot releases.
"""
from __future__ import annotations

import argparse
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import checks, cleanup
from .source import opacity_from_png

NAME = re.compile(r"clouds_alpha_(\d{8})_(\d{4})")


def thumb(a: np.ndarray, regions: list[checks.Region], path: Path) -> None:
    im = Image.fromarray(checks.analysis_grid(a)).convert("RGB").resize((1024, 512), Image.BOX)
    d = ImageDraw.Draw(im)
    s = 1024 / 360
    for r in regions:
        box = ((r.lon0 + 180) * s, (90 - r.lat1) * s, (r.lon1 + 180) * s, (90 - r.lat0) * s)
        d.rectangle(box, outline=(255, 40, 40) if r.big() else (255, 200, 0), width=2)
    im.save(path, quality=80)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("frames")
    ap.add_argument("report")
    ap.add_argument("--thumbs")
    args = ap.parse_args()

    frames = []
    for p in sorted(Path(args.frames).glob("*.png")):
        m = NAME.search(p.name)
        if m:
            frames.append((datetime.strptime(m[1] + m[2], "%Y%m%d%H%M").replace(tzinfo=timezone.utc), p))
    frames.sort()
    thumbs = Path(args.thumbs) if args.thumbs else None
    if thumbs:
        thumbs.mkdir(parents=True, exist_ok=True)

    rows, rejected, dups = [], [], []
    prev_raw = None
    prev_good: np.ndarray | None = None
    prev_frac = None
    run_start = None
    longest = (0, None, None)
    for ts, p in frames:
        op = opacity_from_png(p.read_bytes())
        if prev_raw is not None and np.array_equal(prev_raw, op):
            dups.append(ts)
            run_start = run_start or ts
            continue
        if run_start is not None:
            # previous unique frame stayed live from (run_start - 3h) to ts
            hours = (ts - run_start).total_seconds() / 3600 + 3
            if hours > longest[0]:
                longest = (hours, run_start, ts)
            run_start = None
        prev_raw = op
        res = checks.check(op, age_h=None, prev_fraction=prev_frac, expect_full_size=False)
        a = checks.analysis_grid(op)
        cleaned, cst = cleanup.clean(a, checks.analysis_grid(prev_good) if prev_good is not None else None, res)
        if thumbs and res.ok and ts.hour == 12 and ts.day % 7 == 0:
            thumb(cleaned, res.regions, thumbs / f"cleaned_{ts:%Y%m%d_%H%M}.jpg")
        rows.append((ts, res, cst))
        if res.ok:
            prev_good, prev_frac = op, res.fraction
        else:
            rejected.append((ts, res))
            if thumbs:
                thumb(op, res.regions, thumbs / f"rejected_{ts:%Y%m%d_%H%M}.jpg")

    n_all, n_uniq = len(frames), len(rows)
    fr = np.array([r[1].fraction for r in rows])
    seam_frames = sum(1 for r in rows if r[2]["seam_rows"])
    small_frames = sum(1 for r in rows if r[1].ok and r[1].small_regions)
    lines = [
        "# Archive test report: cloud checks",
        "",
        f"- Frames: {n_all} slots, {frames[0][0]:%Y-%m-%d} to {frames[-1][0]:%Y-%m-%d %H:%M} UTC "
        f"(source: archive 2K stills).",
        f"- Unchanged (same image as the slot before; live job sees a 304 and publishes nothing): "
        f"**{len(dups)}** ({len(dups) / n_all:.0%}).",
        f"- Longest freeze: one image stayed live for **{longest[0]:.0f} h** "
        f"({longest[1]:%d %b %H:%M} to {longest[2]:%d %b %H:%M})." if longest[1] else "- No freezes.",
        f"- New images checked: **{n_uniq}**. Rejected: **{len(rejected)}**.",
        f"- Accepted with small defects patched from the previous image: {small_frames}.",
        f"- Frames with seam rows blended: {seam_frames}.",
        f"- Cloud fraction 60S-60N: min {fr.min():.3f}, median {np.median(fr):.3f}, max {fr.max():.3f}; "
        f"largest change between new images {np.abs(np.diff(fr)).max():.3f}.",
        "",
        "## Rejected images",
        "",
    ]
    if rejected:
        lines += ["| Slot (UTC) | Reason |", "|---|---|"]
        for ts, res in rejected:
            lines.append(f"| {ts:%Y-%m-%d %H:%M} | {'; '.join(res.reasons)} |")
        if thumbs:
            rel = Path(thumbs).resolve().relative_to(Path(args.report).resolve().parent).as_posix()
            lines.append("")
            lines += [f"![{ts:%Y-%m-%d %H:%M} rejected]({rel}/rejected_{ts:%Y%m%d_%H%M}.jpg)" for ts, _ in rejected]
            lines.append("")
            lines.append("Red boxes: streak areas that caused the rejection. Yellow: small areas that would be patched.")
    else:
        lines.append("None.")
    lines += ["", "## Accepted images with patched defects", ""]
    any_small = False
    for ts, res, cst in rows:
        if res.ok and (res.small_regions or cst["seam_rows"]):
            any_small = True
            what = [str(r) for r in res.small_regions]
            if cst["seam_rows"]:
                what.append(f"{cst['seam_rows']} seam rows")
            lines.append(f"- {ts:%Y-%m-%d %H:%M}: {'; '.join(what)} ({cst['patched_pct']}% of map)")
    if not any_small:
        lines.append("None.")
    lines += ["", "## Unchanged slots", "", ", ".join(f"{t:%m-%d %H}" for t in dups) or "None.", ""]
    Path(args.report).write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:12]))


if __name__ == "__main__":
    main()
