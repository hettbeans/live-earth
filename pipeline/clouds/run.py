"""Hourly cloud job: primary (live-cloud-maps) + composite (own infrared mosaic),
then choose which one the phone sees.

  python -m pipeline.clouds.run                      # live run (needs SG_* environment)
  python -m pipeline.clouds.run --dry-run            # no upload; files go to ./out
  python -m pipeline.clouds.run --force composite    # treat the primary as not fresh (switch test)
  python -m pipeline.clouds.run --bootstrap-bg 5     # fill the composite's clear-sky background

Choice (Handoff 02): the primary if it is fresh (observed_at <= 6 h old) and its
newest image passed the checks; otherwise the newest accepted composite if it
is fresh; otherwise keep the last good image with status "stale".

Order on the server: image files, then state.json, then manifest.json last
(temp name + rename). The two sources are processed independently: if one
raises, the other is still published and the run fails at the end.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import numpy as np

from ..common import feed
from ..common.remote import Remote
from ..composite import background, build, mosaic, opacity
from . import checks, cleanup, encode, source

log = logging.getLogger("clouds")

KEEP_SETS = 24                          # clouds/ (what the manifest can point at)
KEEP_COMPARE = 24                       # compare/ (every accepted composite)
HISTORY = 168                           # hourly entries kept in state.json (a week)
PREV_MAX_AGE = timedelta(hours=12)      # older images are not used for patching
FRESH = timedelta(hours=checks.MAX_AGE_H)
FIT_MAX_GAP = timedelta(hours=2)        # tone fit only when both sources are this close in time
SET_FILE = re.compile(r"^(\d{10}|\d{12}c)-(\d+)\.webp$")   # primary YYYYMMDDHH, composite YYYYMMDDHHMMc
SAT_NAMES = {"goes19": "GOES-19", "goes18": "GOES-18", "himawari9": "Himawari-9",
             "meteosat12": "Meteosat-12", "meteosat9": "Meteosat-9"}


def annotate(level: str, msg: str) -> None:
    """GitHub Actions annotation (shows on the run summary)."""
    print(f"::{level}::{msg}", flush=True)


def hours(td: timedelta) -> float:
    return td.total_seconds() / 3600


class Job:
    def __init__(self, dry_run: bool, out: str):
        self.remote = None if dry_run else Remote.from_env()
        self.out = Path(out)
        self.run_at = feed.now()
        self.errors: list[str] = []
        if self.remote:
            who = self.remote.run(f"hostname; ls -A {self.remote.path} | head -20 | tr '\\n' ' '").stdout.decode()
            who = who.split("\n", 1)
            log.info("Server %s; feed folder: %s", who[0], who[1].strip() if len(who) > 1 else "")
            self.state = self.remote.read_json(feed.STATE_FILE) or {"version": 1}
            self.manifest = self.remote.read_json(feed.MANIFEST_FILE)
            self.store = self.remote
        else:
            p = self.out / "state.json"
            self.state = json.loads(p.read_text()) if p.exists() else {"version": 1}
            self.manifest = None
            self.store = build.DirStore(self.out)
        migrate(self.state)

    def fail(self, what: str, e: Exception) -> None:
        log.exception("%s failed", what)
        annotate("error", f"{what} failed: {e}"[:500])
        self.errors.append(f"{what}: {e}")

    def load_image(self, rel: str | None) -> np.ndarray | None:
        if not rel:
            return None
        b = self.store.read(rel)
        return encode.decode_grey(b) if b else None

    def put_set(self, folder: str, set_id: str, blobs: dict[int, bytes]) -> tuple[dict, dict]:
        """Write a 8192/4096/2048 set to <folder>/ and verify it on the server."""
        files = {str(w): f"{folder}/{set_id}-{w}.webp" for w in blobs}
        sums = {str(w): encode.sha256(b) for w, b in blobs.items()}
        (self.out / folder).mkdir(parents=True, exist_ok=True)
        for w, b in blobs.items():
            (self.out / files[str(w)]).write_bytes(b)
            log.info("Encoded %s %d: %.1f MB", set_id, w, len(b) / 1e6)
        if self.remote:
            self.remote.upload([self.out / f for f in files.values()], folder)
            remote_sums = self.remote.sha256(list(files.values()))
            for k, rel in files.items():
                if remote_sums.get(rel) != sums[k]:
                    raise RuntimeError(f"uploaded {rel} checksum mismatch")
            log.info("Uploaded and verified %s", ", ".join(files.values()))
        return files, sums


def migrate(state: dict) -> None:
    """Handoff 01 state keys -> Handoff 02 names."""
    for old, new in (("last_good", "primary"), ("last_result", "primary_result"), ("source", "primary_fetch")):
        if old in state and new not in state:
            state[new] = state.pop(old)
    state["version"] = 2


# --------------------------------------------------------------------- primary
def process_primary(job: Job) -> np.ndarray | None:
    """Fetch/check/clean/upload a new primary image. Returns its 2048 map if one was accepted."""
    st = job.state
    fi = st.get("primary_fetch", {})
    f = source.fetch(fi.get("etag"), fi.get("last_modified"))
    log.info("Primary fetch: HTTP %s, ETag %s, Last-Modified %s, %d bytes",
             f.status, f.etag, f.last_modified, len(f.body))
    if f.status == 304:
        log.info("Primary unchanged since last check.")
        return None

    obs, how = source.observed_at(f)
    age_h = hours(f.fetched_at - obs)
    log.info("Primary observed_at %s (%s), %.1f h old", feed.iso(obs), how, age_h)
    new_fetch = {"etag": f.etag, "last_modified": f.last_modified, "changed_at": feed.iso(job.run_at)}

    last = st.get("primary")
    recent = bool(last) and obs - feed.parse_iso(last["observed_at"]) <= PREV_MAX_AGE
    if last and feed.parse_iso(last["observed_at"]) >= obs:
        log.info("New ETag but observed_at %s is not newer than the current primary; keeping it.", feed.iso(obs))
        st["primary_fetch"] = new_fetch
        return None

    try:
        op = source.opacity_from_png(f.body)
    except Exception as e:  # noqa: BLE001 - a broken image is a failed check, not a crash
        op, reasons, res = None, [f"cannot decode source PNG: {e}"], None
    else:
        res = checks.check(op, age_h=age_h, prev_fraction=last["fraction"] if recent else None)
        reasons = res.reasons
        log.info("Primary cloud fraction %.3f; %d defect regions; %d seam rows",
                 res.fraction, len(res.regions), int(res.seams.sum() // checks.SEAM_TILE))

    st["primary_fetch"] = new_fetch          # don't re-check the same image every hour
    if reasons:
        log.warning("Primary REJECTED: %s", "; ".join(reasons))
        annotate("warning", "Primary image rejected: " + "; ".join(reasons)[:300])
        st["primary_result"] = {"checked_at": feed.iso(job.run_at), "status": "rejected",
                                "observed_at": feed.iso(obs), "reasons": reasons}
        return None

    prev = job.load_image(last["files"]["8192"]) if recent else None
    log.info("Previous primary for patching: %s", "yes" if prev is not None else "none")
    cleaned, cst = cleanup.clean(op, prev, res)
    log.info("Primary cleanup: %s", cst)
    blobs = encode.encode(cleaned)
    set_id = obs.strftime("%Y%m%d%H")
    files, sums = job.put_set("clouds", set_id, blobs)
    note = "" if not (cst["small_regions"] or cst["seam_rows"]) else \
        f"Patched {cst['patched_pct']}% of the map from the previous image."
    st["primary"] = {"set": set_id, "observed_at": feed.iso(obs), "observed_how": how,
                     "fraction": round(res.fraction, 4), "files": files, "sha256": sums, "note": note}
    st["primary_result"] = {"checked_at": feed.iso(job.run_at), "status": "ok",
                            "observed_at": feed.iso(obs), "cleanup": cst}
    return encode.decode_grey(blobs[2048])


def primary_fresh(job: Job) -> tuple[bool, str]:
    p, r = job.state.get("primary"), job.state.get("primary_result", {})
    if not p:
        return False, "no primary image yet"
    if r.get("status") == "rejected" and r.get("observed_at", "") > p["observed_at"]:
        return False, "newest primary image failed checks (" + "; ".join(r.get("reasons", []))[:200] + ")"
    age = job.run_at - feed.parse_iso(p["observed_at"])
    if age > FRESH:
        return False, f"primary not updated for {hours(age):.0f} h"
    return True, ""


# ------------------------------------------------------------------- composite
def process_composite(job: Job, primary_small: np.ndarray | None) -> None:
    st = job.state
    bg = background.Background(job.store, st.setdefault("composite_bg", {}))
    lut_rec = st.get("composite_lut") or {}
    last = st.get("composite")
    cache: dict = {}

    def prev_img():
        if "img" not in cache:
            ok = last and job.run_at - feed.parse_iso(last["observed_at"]) <= PREV_MAX_AGE
            cache["img"] = job.load_image(last["files"]["8192"]) if ok else None
        return cache["img"]

    def prev_for(missing: list[str]):
        """Previous composite, if every missing satellite's data in it is <= 6 h old."""
        if not last:
            return None
        for n in missing:
            t = last.get("sats", {}).get(n, {}).get("time")
            if not t or job.run_at - feed.parse_iso(t) > FRESH:
                log.warning("Previous composite has no fresh %s data (%s)", n, t)
                return None
        return prev_img()

    c = build.build(job.run_at, bg, lut_rec.get("curve"), prev_for)
    sats = c.sats
    for n in c.filled_from_prev:
        sats[n] = {"status": f"filled from previous composite ({sats[n]['status']})",
                   "time": last["sats"][n]["time"]}
    result = {"checked_at": feed.iso(job.run_at), "status": "ok",
              "observed_at": feed.iso(c.observed_at) if c.observed_at else None, "sats": sats}
    for n, s in sats.items():
        log.info("Composite %-10s %s %s", n, s["time"], s["status"])

    # Tone match: fit the curve once per primary image, when both are close in time.
    p = st.get("primary")
    ok, _ = primary_fresh(job)
    if ok and p and (p["set"] != lut_rec.get("primary_set") or not lut_rec) and \
            c.raw_small is not None and abs(c.observed_at - feed.parse_iso(p["observed_at"])) <= FIT_MAX_GAP:
        small = primary_small if primary_small is not None else job.load_image(p["files"]["2048"])
        if small is not None:
            curve, stats = opacity.fit_lut(c.raw_small, small, lut_rec.get("curve"))
            st["composite_lut"] = {"curve": curve, "fitted_at": feed.iso(job.run_at),
                                   "primary_set": p["set"], "composite_observed_at": feed.iso(c.observed_at), **stats}
            log.info("Tone curve refitted against primary %s: %s", p["set"], stats)

    reasons = list(c.reasons)
    res = None
    if not reasons:
        recent = last and c.observed_at - feed.parse_iso(last["observed_at"]) <= PREV_MAX_AGE
        res = checks.check(c.op, age_h=hours(job.run_at - c.observed_at),
                           prev_fraction=last["fraction"] if recent else None, zero_holes=False)
        reasons = res.reasons
        log.info("Composite cloud fraction %.3f; %d defect regions; %d seam rows",
                 res.fraction, len(res.regions), int(res.seams.sum() // checks.SEAM_TILE))
    if reasons:
        log.warning("Composite REJECTED: %s", "; ".join(reasons))
        annotate("warning", "Composite rejected: " + "; ".join(reasons)[:300])
        st["composite_result"] = dict(result, status="rejected", reasons=reasons)
        return

    needs_prev = res.small_regions or (res.seams is not None and res.seams.any())
    cleaned, cst = cleanup.clean(c.op, prev_img() if needs_prev else None, res)
    log.info("Composite cleanup: %s", cst)
    blobs = encode.encode(cleaned)
    set_id = c.observed_at.strftime("%Y%m%d%H%M") + "c"
    files, sums = job.put_set("compare", set_id, blobs)
    notes = []
    if c.filled_from_prev:
        notes.append(", ".join(SAT_NAMES[n] for n in c.filled_from_prev) + " area from the previous composite.")
    if cst["small_regions"] or cst["seam_rows"]:
        notes.append(f"Patched {cst['patched_pct']}% of the map from the previous composite.")
    st["composite"] = {"set": set_id, "observed_at": feed.iso(c.observed_at), "sats": sats,
                       "fraction": round(res.fraction, 4), "files": files, "sha256": sums,
                       "filled_from_prev": c.filled_from_prev, "note": " ".join(notes)}
    st["composite_result"] = dict(result, cleanup=cst)
    prune(job, "compare", KEEP_COMPARE, {set_id})


# --------------------------------------------------------------------- publish
def prune(job: Job, folder: str, keep_n: int, keep: set[str]) -> None:
    if not job.remote:
        return
    names = job.remote.listdir(folder)
    order = lambda s: s[:12].ljust(12, "0")        # noqa: E731 - sort primary and composite ids by time
    sets = sorted({m[1] for n in names if (m := SET_FILE.match(n))}, key=order, reverse=True)
    keep = set(sets[:keep_n]) | keep
    old = [f"{folder}/{n}" for n in names if (m := SET_FILE.match(n)) and m[1] not in keep]
    if old:
        log.info("Deleting %d old files from %s/", len(old), folder)
        job.remote.delete(old)


def set_of(rec: dict | None) -> str | None:
    m = rec and SET_FILE.match(Path(rec["files"]["8192"]).name)
    return m[1] if m else None


def publish(job: Job, force: str) -> None:
    st, man = job.state, job.manifest
    fresh, why = primary_fresh(job)
    comp = st.get("composite")
    comp_ok = bool(comp) and job.run_at - feed.parse_iso(comp["observed_at"]) <= FRESH
    if force == "composite" and fresh:
        if comp_ok:
            fresh, why = False, "forced to composite by workflow input"
        else:
            annotate("warning", "Forced switch ignored: no fresh composite to switch to")

    if fresh:
        src, rec = "matteason", st["primary"]
        files, sums = rec["files"], rec["sha256"]
    elif comp_ok:
        src, rec = "composite", comp
        files = {k: f"clouds/{Path(v).name}" for k, v in comp["files"].items()}
        sums = comp["sha256"]
        log.info("Using the composite: %s", why)
    else:
        src, rec = None, None

    if rec:
        clouds = {"observed_at": rec["observed_at"], "files": files, "sha256": sums,
                  "status": "ok", "source": src, "note": rec.get("note", "")}
    elif man:
        old = man["clouds"]
        note = f"No source passed its checks ({why}; composite: " + \
               "; ".join(st.get("composite_result", {}).get("reasons", ["none accepted"])) + "). Keeping last good image."
        clouds = {"observed_at": old["observed_at"], "files": old["files"], "sha256": old["sha256"],
                  "status": "stale", "source": old.get("source", "matteason"), "note": note[:400]}
        annotate("warning", "Clouds stale: " + note[:300])
    else:
        clouds = None

    entry = {"run_at": feed.iso(job.run_at),
             "published": clouds["source"] if clouds and clouds["status"] == "ok" else "stale",
             "served_observed_at": clouds["observed_at"] if clouds else None,
             "primary": {k: (st.get("primary") or {}).get(k) for k in ("set", "observed_at", "fraction")}
             | {"status": st.get("primary_result", {}).get("status"), "fresh": fresh},
             "composite": {"set": (comp or {}).get("set"), "fraction": (comp or {}).get("fraction"),
                           **{k: st.get("composite_result", {}).get(k) for k in ("status", "observed_at", "reasons")},
                           "sats": {n: s["time"] for n, s in st.get("composite_result", {}).get("sats", {}).items()}},
             "errors": job.errors}
    st["history"] = (st.get("history", []) + [entry])[-HISTORY:]

    changed = clouds is not None and (not man or man.get("clouds") != clouds)
    new_man = feed.new_manifest(man, clouds) if changed else None
    if not job.remote:
        job.out.mkdir(parents=True, exist_ok=True)
        if new_man:
            (job.out / "manifest.json").write_bytes(feed.dumps(new_man))
        (job.out / "state.json").write_bytes(feed.dumps(st))
        log.info("Dry run: would publish %s; wrote %s", clouds and clouds["source"], job.out.resolve())
        return

    if src == "composite" and changed:
        job.remote.copy([(comp["files"][k], files[k]) for k in files])
        remote_sums = job.remote.sha256(list(files.values()))
        if any(remote_sums.get(files[k]) != sums[k] for k in files):
            raise RuntimeError("copied composite checksum mismatch")
    job.remote.write_atomic(feed.STATE_FILE, feed.dumps(st))
    if new_man:
        job.remote.write_atomic(feed.MANIFEST_FILE, feed.dumps(new_man))
        log.info("manifest.json written: %s, status %s, observed %s", clouds["source"], clouds["status"],
                 clouds["observed_at"])
        log.info("cache flush: %s", job.remote.flush_cache(feed.DOMAIN))
        hdrs = feed.verify_live(job.remote, new_man["generated_at"])
        log.info("public manifest verified (x-proxy-cache: %s)", hdrs.get("x-proxy-cache", "none"))
    else:
        log.info("Manifest unchanged (%s)", clouds and clouds["source"])
    if clouds is None:
        raise SystemExit(f"No good cloud image has been published yet: {why}")
    keep = {s for s in (set_of(st.get("primary")), set_of({"files": clouds["files"]})) if s}
    prune(job, "clouds", KEEP_SETS, keep)


# ------------------------------------------------------------------- bootstrap
def bootstrap(job: Job, days: int) -> None:
    """Fill the clear-sky background from the last `days` days (one scene per
    3-hour bin per day, at 2048), then fit a first tone curve against the
    current primary."""
    st = job.state
    bg = background.Background(job.store, st.setdefault("composite_bg", {}))
    today = job.run_at.date()
    times = [datetime.combine(today - timedelta(days=d), time(0), timezone.utc)
             + timedelta(hours=b * background.BINS_H, minutes=90)
             for d in range(days - 1, -1, -1) for b in range(24 // background.BINS_H)]
    times = [t for t in times if t <= job.run_at - timedelta(minutes=30)]
    for i, t in enumerate(times):
        scenes, status = build.fetch(t, background.BG_W, at=t)
        miss = [n for n, s in status.items() if s["status"] != "ok"]
        if scenes:
            bt, _, _ = mosaic.blend(scenes, background.BG_W)
            bg.update(t, bt)
        log.info("Background %d/%d %s: %d scenes%s", i + 1, len(times), feed.iso(t), len(scenes),
                 f" (missing {', '.join(miss)})" if miss else "")
        if job.remote and i % 8 == 7:          # keep progress if the job is cut short
            job.remote.write_atomic(feed.STATE_FILE, feed.dumps(st))

    p = st.get("primary")
    small = job.load_image(p["files"]["2048"]) if p else None
    if small is not None:
        at = feed.parse_iso(p["observed_at"])
        c = build.build(at, bg, None, lambda m: None, at=at, update_bg=False)
        if c.raw_small is not None:
            curve, stats = opacity.fit_lut(c.raw_small, small, None)
            st["composite_lut"] = {"curve": curve, "fitted_at": feed.iso(job.run_at),
                                   "primary_set": p["set"], "composite_observed_at": p["observed_at"], **stats}
            log.info("First tone curve against primary %s: %s", p["set"], stats)
        else:
            log.warning("No tone fit: %s", "; ".join(c.reasons))
    if job.remote:
        job.remote.write_atomic(feed.STATE_FILE, feed.dumps(st))
    else:
        (job.out / "state.json").write_bytes(feed.dumps(st))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", default="out")
    ap.add_argument("--force", choices=["auto", "composite"], default="auto")
    ap.add_argument("--bootstrap-bg", type=int, metavar="DAYS", default=0)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s", stream=sys.stdout)

    job = Job(args.dry_run, args.out)
    if args.bootstrap_bg:
        bootstrap(job, args.bootstrap_bg)
        return

    primary_small = None
    try:
        primary_small = process_primary(job)
    except Exception as e:  # noqa: BLE001 - still try the composite
        job.fail("primary", e)
    job.state["composite_result"] = {"checked_at": feed.iso(job.run_at), "status": "error"}   # until it finishes
    try:
        process_composite(job, primary_small)
    except Exception as e:  # noqa: BLE001 - still publish the primary
        job.fail("composite", e)
    publish(job, args.force)
    if job.errors:
        raise SystemExit("Run failed: " + " | ".join(job.errors)[:1000])


if __name__ == "__main__":
    main()
