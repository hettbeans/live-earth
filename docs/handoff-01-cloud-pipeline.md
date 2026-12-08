# Handoff 01 — Marble cloud pipeline

**For:** Claude Code. **Design reference:** `docs/marble-design-spec.md` (read the "Feed contract" and "Fixing Google's flaws" sections first).

## Goal
An hourly job that fetches the live global cloud map, checks it, cleans it, and publishes it to `https://earth.activated.media/feed/`, so the phone never sees a broken or default cloud map.

## Repo
- Local root: `Claude Projects/Live Earth/` (already exists, holds `CLAUDE.md` and `docs/`). Make it a git repo and push it to a new **public** GitHub repo `live-earth`.
- Layout:
  - `docs/` — spec and handoffs (already there)
  - `pipeline/clouds/` — Python job
  - `pipeline/common/` — manifest and upload helpers (lightning reuses them later)
  - `tools/preview.html` — visual QA page
  - `.github/workflows/clouds.yml`
  - `android/` — later (Handoff 03)
- Python 3.12, Pillow + numpy only. No secrets in the repo.

## Job: `.github/workflows/clouds.yml`
- Schedule: hourly at minute 17 (`17 * * * *`), plus `workflow_dispatch`.
- `concurrency: clouds` so runs never overlap.

## Steps
1. **Fetch** `https://clouds.matteason.co.uk/images/8192x4096/clouds-alpha.png` with a conditional GET (`If-None-Match` / `If-Modified-Since`, keeping the previous ETag in the feed's `state.json`). If unchanged (304), exit without publishing.
2. **Timestamp:** `observed_at` comes from the response's `Last-Modified`. If it's missing, use fetch time rounded down to the 3-hour slot, and log that.
3. **Convert** the alpha channel to an 8-bit greyscale cloud-opacity map (8192×4096).
4. **Checks.** Reject the image (keep the last good one, set `status: "stale"`) if any check fails:
   - Dimensions are not 8192×4096.
   - `observed_at` is more than 6 h old.
   - **Holes:** between 60°S and 60°N, any rectangular-ish region ≥ about 3° × 3° with near-zero opacity and hard straight edges. Distinguish this from real clear sky with an edge-sharpness test on the region's boundary. Tune it on the archive (below).
   - **Global cloud fraction** (mean opacity, 60°S–60°N) outside 0.25–0.85, or changed by more than 0.15 since the last good image.
5. **Cleanup on accepted images:**
   - **Poles:** the source mirrors the image near the poles. From |60°| to |72°| latitude, cross-fade to a blurred, low-contrast version of the same image. Above |72°|, keep only that soft field. No visible edge.
   - **Seams:** detect horizontal banding (row-to-row jumps far above the local median). Blend the affected rows with the previous good image.
   - **Small holes:** fill holes under the reject threshold from the previous good image, with a feathered mask.
6. **Encode** greyscale WebP at 8192, 4096 and 2048 widths (quality ~85). Record SHA-256 for each.
7. **Publish** over SSH/rsync to SiteGround:
   - Upload `clouds/<YYYYMMDDHH>-<width>.webp` first, then `state.json`, then `manifest.json` last (write to a temp name and rename, so the phone never reads a half-written manifest).
   - Keep the newest 24 cloud sets and delete older ones. Deleting old feed files is approved for this folder only.
   - **SiteGround cache:** activated.media sits behind SiteGround's proxy cache, which has served stale 304s before (see `team-calendars/CLAUDE.md`). Exclude `/feed/` from caching, or flush the cache after each publish. Verify with `curl -sI` that a fresh `manifest.json` isn't answered with `x-proxy-cache: HIT`.
8. **On any failure:** leave the live manifest untouched, and fail the workflow run so GitHub emails Aaron.

## Testing
- **Test data:** an archive of 8192×4096 images every 3 hours since 10 March 2026 exists as GitHub releases (maintained by Joshua Binswanger, linked from the live-cloud-maps README). Pull a few weeks of it. Run the checks across the whole set, and list every rejected image with its reason. Expect a handful of rejections, not dozens.
- **`tools/preview.html`:** a Three.js globe that loads `manifest.json` from the live feed (or a local folder), shows the clouds over a Blue Marble texture, and prints `observed_at`, `status` and cloud fraction. Use it to compare before and after cleanup, especially at the poles.

## Server (ready, 2026-12-08)
- Subdomain `earth.activated.media` exists, and HTTPS answers 200 (SiteGround's `Default.html` placeholder; leave it or replace it with a one-line page).
- Feed folder created: `/home/u3009-x49ogzstuaze/www/earth.activated.media/public_html/feed`.
- Secrets to set: `SG_HOST=ssh.activated.media`, `SG_PORT=18765`, `SG_USER=u3009-x49ogzstuaze`, `SG_PATH=/home/u3009-x49ogzstuaze/www/earth.activated.media/public_html/feed`, `SG_KEY` (below).

## SSH keys
- **For GitHub Actions, use only the dedicated key:** `AI Website Builder/tools/.deploy/marble_feed_ed25519` (no passphrase). It's imported in SiteGround as `marble-feed`, and a login with it was verified on 2026-12-08. Set `SG_KEY` straight from the file (`gh secret set SG_KEY < .../marble_feed_ed25519`). Never print it or commit it.
- **Never put the `claude-deploy@mdw` key (`.deploy/id_ed25519`) into GitHub.** It's imported on every MDW client site, so a leak would expose all of them. Local setup work can use the marble key too, so you shouldn't need the deploy key at all.

## Your setup tasks
- Write and upload `feed/.htaccess`: permissive CORS (`Access-Control-Allow-Origin: *`), short cache on `manifest.json` (e.g. `max-age=300`), long cache on the WebP files, which never change.

## Done when
- The workflow has run green for 24 hours.
- `manifest.json` updates every 3 hours.
- The archive test report is reviewed.
- `preview.html` shows clean clouds with no hard edges at the poles.
