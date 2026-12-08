# Handoff 02 — Backup cloud source: our own infrared mosaic

**For:** Claude Code. **Read first:** `CLAUDE.md`, `docs/marble-design-spec.md`, and `docs/archive-test-report.md`.

## Why
The archive test showed the primary source (live-cloud-maps) freezes: half the 3-hour slots were unchanged, and one image stayed live for 111 hours. Our checks keep bad images out, but they can't make a frozen source fresh. That's Google's stuck-clouds problem again. This handoff builds a second, independent source from raw satellite data, so the feed stays fresh when the primary stalls.

## Goal
An hourly global cloud-opacity map built from five geostationary satellites' infrared channels, in exactly the same format as the primary (8192×4096 greyscale, equirectangular, brightness = cloud opacity), so the phone can't tell which source it's showing.

## Sources (all free; verify each before building on it)
| Satellite | Position | Data | Access |
|---|---|---|---|
| GOES-19 (East) | 75.2°W | ABI L2 CMIPF, band 13 (10.3 µm), full disk | AWS `noaa-goes19`, no account |
| GOES-18 (West) | 137.2°W | same | AWS `noaa-goes18`, no account |
| Himawari-9 | 140.7°E | band 13 full disk. Prefer NOAA's ISatSS L2 full-disk NetCDF in `noaa-himawari9` (same fixed-grid format as GOES) over the raw HSD segments | AWS `noaa-himawari9`, no account |
| Meteosat-12 (MTG-I1) | 0° | FCI IR 10.5 µm, full disc | EUMETView WMS `https://view.eumetsat.int/geoserver/wms`, requested in EPSG:4326 |
| Meteosat-9 (IODC) | 45.5°E | SEVIRI IR 10.8 µm (covers the Indian Ocean gap) | EUMETView WMS |

- Check the EUMETView layer names with `GetCapabilities`. Confirm Meteosat-9 IODC is still operating; if it has been replaced, use whatever EUMETSAT now runs over the Indian Ocean.
- Prefer the WMS for both Meteosats. The full FCI L1c files from the Data Store are far heavier. If a WMS layer only offers coloured or enhanced renderings, pick the plainest greyscale IR one and document how its pixel values map to temperature.
- EUMETSAT Data Store credentials: Aaron has registered. If any step needs them, ask him to add `EUMETSAT_CONSUMER_KEY` and `EUMETSAT_CONSUMER_SECRET` as repo secrets himself (from the API key page of his Data Store profile). The lightning handoff will need them anyway.
- Use the newest image from each satellite no older than 60 minutes. Record each satellite's time in `state.json`.

## Building the mosaic
1. **Reproject** each satellite to the 8192×4096 equirectangular grid (pyproj/pyresample; satpy is fine if it saves time).
2. **Blend** overlaps by viewing angle: weight each pixel by how directly the satellite looks at it (e.g. cosine of the satellite zenith angle), feathered so no seams show. Drop pixels beyond about 75° from a satellite's sub-point.
3. **Infrared → cloud opacity.** Cold cloud tops are opaque; the warm surface is clear. A fixed temperature threshold fails over cold winter land and deserts, so use a **clear-sky background**: keep a small per-pixel record of the warmest brightness temperature seen over the last ~5 days (a 2048×1024 file in the feed's state is enough), and map opacity from how much colder each pixel is than that background. Tune the ramp so thin cirrus is faint and deep convection is solid.
4. **Tone-match to the primary.** When both sources are fresh, compare them and fit the composite's curve so cloud fraction and contrast match within a few percent. Swapping sources must not visibly change the look.
5. **Poles and seams:** run the same cleanup as the primary (pole fade from |60°| to |72°|, seam blending). Run the same checks (holes, cloud fraction, staleness), adapted where geostationary coverage ends.
6. **Missing satellite:** if one satellite's image is missing or older than 60 minutes, fill its area from the previous composite and mark it in `state.json`. If two or more are missing, reject the composite.

## Choosing what to publish
Each hourly run:
1. Process the primary as now.
2. Build the composite.
3. Publish the primary if it's fresh (`observed_at` ≤ 6 h old) and passed its checks. Otherwise publish the composite if it passed its checks. Otherwise keep the last good image and set `status: "stale"`.
4. Set the manifest's new `clouds.source` field to `matteason` or `composite` (see the updated feed contract in the spec).
5. **Side by side:** also publish every accepted composite to `feed/compare/` (newest 24 only), whichever source is live, so the two can be compared for a week.

Runtime budget: the whole job must finish within the 20-minute limit. If downloads make it too slow, split the composite into its own workflow (e.g. minute 37) that writes its result to the feed's state, and let the main job pick it up.

## QA
- `tools/preview.html`: add a switch between live, primary and composite, plus a split view (left half primary, right half composite) on the same globe.
- Report (`docs/composite-report.md`): for one day of hourly runs, give the cloud fraction of each source, the difference between them, which source was published each hour, and any rejects with reasons. Include side-by-side snapshots of at least one region per satellite and both poles.
- Check the seams between satellites closely, especially Meteosat-12 / Meteosat-9 / Himawari over the Indian Ocean and GOES-18 / Himawari over the Pacific.

## Done when
- The composite has run hourly for 24 hours with no failed runs.
- At least once, the feed has switched to the composite because the primary was over 6 h old, and back again. If it doesn't happen naturally, simulate it with a `workflow_dispatch` input that forces the switch.
- The comparison report is written, and the two sources look alike in the split view.
- Spec credits are updated (already done in `docs/marble-design-spec.md`), and nothing else in the feed contract changed.
