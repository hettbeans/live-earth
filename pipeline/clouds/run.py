"""Hourly cloud job: fetch -> check -> clean -> encode -> publish.

  python -m pipeline.clouds.run            # live run (needs SG_* environment)
  python -m pipeline.clouds.run --dry-run  # fetch/check/clean/encode into ./out, no upload

Order on the server: clouds/*.webp, then state.json, then manifest.json last
(temp name + rename). Any error before the manifest step leaves the live
manifest untouched; the process exits non-zero so the workflow run fails.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

from ..common import feed
from ..common.remote import Remote
from . import checks, cleanup, encode, source

log = logging.getLogger("clouds")

KEEP_SETS = 24
PREV_MAX_AGE = timedelta(hours=12)     # older "last good" images are not used for blending
SET_FILE = re.compile(r"^(\d{10})-(\d+)\.webp$")


def annotate(level: str, msg: str) -> None:
    """GitHub Actions annotation (shows on the run summary)."""
    print(f"::{level}::{msg}", flush=True)


def publish_json(remote: Remote, state: dict, manifest: dict | None) -> None:
    remote.write_atomic(feed.STATE_FILE, feed.dumps(state))
    if manifest is not None:
        remote.write_atomic(feed.MANIFEST_FILE, feed.dumps(manifest))
        log.info("manifest.json written (status %s)", manifest["clouds"]["status"])
        log.info("cache flush: %s", remote.flush_cache(feed.DOMAIN))
        hdrs = feed.verify_live(remote, manifest["generated_at"])
        log.info("public manifest verified (x-proxy-cache: %s)", hdrs.get("x-proxy-cache", "none"))


def mark_stale(remote: Remote, state: dict, manifest: dict | None, note: str) -> None:
    if manifest is None:
        publish_json(remote, state, None)
        raise SystemExit(f"No good cloud image has been published yet: {note}")
    clouds = dict(manifest["clouds"], status="stale", note=note)
    publish_json(remote, state, feed.new_manifest(manifest, clouds))
    annotate("warning", f"Clouds stale: {note}")


def prune(remote: Remote, keep_set: str) -> None:
    names = remote.listdir("clouds")
    sets = sorted({m[1] for n in names if (m := SET_FILE.match(n))}, reverse=True)
    keep = set(sets[:KEEP_SETS]) | {keep_set}
    old = [f"clouds/{n}" for n in names if (m := SET_FILE.match(n)) and m[1] not in keep]
    if old:
        log.info("Deleting %d files from %d old sets", len(old), len(sets) - len(keep & set(sets)))
        remote.delete(old)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", default="out")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stdout)

    remote = None if args.dry_run else Remote.from_env()
    if remote:
        who = remote.run(f"hostname; ls -A {remote.path} | head -20 | tr '\\n' ' '").stdout.decode().split("\n", 1)
        log.info("Server %s; feed folder: %s", who[0], who[1].strip() if len(who) > 1 else "")
    state =(remote.read_json(feed.STATE_FILE) if remote else None) or {"version": 1}
    manifest = remote.read_json(feed.MANIFEST_FILE) if remote else None
    src = state.get("source", {})
    run_at = feed.now()

    f = source.fetch(src.get("etag"), src.get("last_modified"))
    log.info("Fetch: HTTP %s, ETag %s, Last-Modified %s, %d bytes",
             f.status, f.etag, f.last_modified, len(f.body))

    if f.status == 304:
        log.info("Source unchanged since last check.")
        if manifest and manifest["clouds"]["status"] == "ok":
            age = run_at - feed.parse_iso(manifest["clouds"]["observed_at"])
            if age > timedelta(hours=checks.MAX_AGE_H):
                state["last_result"] = {"checked_at": feed.iso(run_at), "status": "stale",
                                        "reasons": ["source not updated"]}
                mark_stale(remote, state, manifest,
                           f"Source has not updated for {age.total_seconds() / 3600:.0f} h; keeping last good image.")
        return

    obs, how = source.observed_at(f)
    age_h = (f.fetched_at - obs).total_seconds() / 3600
    log.info("observed_at %s (%s), %.1f h old", feed.iso(obs), how, age_h)
    new_source = {"etag": f.etag, "last_modified": f.last_modified, "changed_at": feed.iso(run_at)}

    last_good = state.get("last_good")
    recent_good = bool(last_good) and obs - feed.parse_iso(last_good["observed_at"]) <= PREV_MAX_AGE
    if last_good and feed.parse_iso(last_good["observed_at"]) >= obs:
        log.info("New ETag but observed_at %s is not newer than the current image; keeping it.", feed.iso(obs))
        if remote:
            state["source"] = new_source
            remote.write_atomic(feed.STATE_FILE, feed.dumps(state))
        return

    try:
        op = source.opacity_from_png(f.body)
    except Exception as e:  # noqa: BLE001 - a broken image is a failed check, not a crash
        op, decode_error = None, f"cannot decode source PNG: {e}"
    else:
        decode_error = None

    if op is not None:
        res = checks.check(op, age_h=age_h, prev_fraction=last_good["fraction"] if recent_good else None)
        reasons = res.reasons
        log.info("Cloud fraction %.3f; %d defect regions; %d seam rows",
                 res.fraction, len(res.regions), int(res.seams.sum() // checks.SEAM_TILE))
    else:
        res, reasons = None, [decode_error]

    if reasons:
        log.warning("REJECTED: %s", "; ".join(reasons))
        state["source"] = new_source          # don't re-check the same bad image every hour
        state["last_result"] = {"checked_at": feed.iso(run_at), "status": "rejected",
                                "observed_at": feed.iso(obs), "reasons": reasons}
        if remote:
            mark_stale(remote, state, manifest, "New image failed checks: " + "; ".join(reasons)[:300])
        return

    prev = None
    if recent_good and remote:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prev.webp"
            if remote.download(last_good["files"]["8192"], p):
                prev = encode.decode_grey(p.read_bytes())
    log.info("Previous good image for patching: %s", "yes" if prev is not None else "none")

    cleaned, cst = cleanup.clean(op, prev, res)
    log.info("Cleanup: %s", cst)
    blobs = encode.encode(cleaned)
    set_id = obs.strftime("%Y%m%d%H")
    files = {str(w): f"clouds/{set_id}-{w}.webp" for w in blobs}
    sums = {str(w): encode.sha256(b) for w, b in blobs.items()}
    for w, b in blobs.items():
        log.info("Encoded %d: %.1f MB", w, len(b) / 1e6)

    out = Path(args.out)
    (out / "clouds").mkdir(parents=True, exist_ok=True)
    for w, b in blobs.items():
        (out / files[str(w)]).write_bytes(b)

    clouds = {"observed_at": feed.iso(obs), "files": files, "sha256": sums, "status": "ok",
              "note": "" if not (cst["small_regions"] or cst["seam_rows"]) else
              f"Patched {cst['patched_pct']}% of the map from the previous image."}
    state.update({
        "source": new_source,
        "last_good": {"set": set_id, "observed_at": feed.iso(obs), "observed_how": how,
                      "fraction": round(res.fraction, 4), "files": files, "sha256": sums},
        "last_result": {"checked_at": feed.iso(run_at), "status": "ok", "observed_at": feed.iso(obs),
                        "cleanup": cst},
    })
    if not remote:
        (out / "manifest.json").write_bytes(feed.dumps(feed.new_manifest(manifest, clouds)))
        (out / "state.json").write_bytes(feed.dumps(state))
        log.info("Dry run: wrote %s", out.resolve())
        return

    remote.upload([out / files[k] for k in files], "clouds")
    remote_sums = remote.sha256(list(files.values()))
    for k, rel in files.items():
        if remote_sums.get(rel) != sums[k]:
            raise RuntimeError(f"uploaded {rel} checksum mismatch")
    log.info("Uploaded and verified %d files for set %s", len(files), set_id)
    publish_json(remote, state, feed.new_manifest(manifest, clouds))
    prune(remote, set_id)


if __name__ == "__main__":
    main()
