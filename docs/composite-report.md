# Composite cloud source — comparison report

Generated 2026-12-11T04:09:06Z by `tools/composite_report.py` from the feed's `state.json` (copied over SSH, because SiteGround's anti-bot answered this PC's IP with a captcha), covering 55 hourly runs (2026-12-08T22:47:17Z to 2026-12-11T03:30:56Z).

## What happened

- **The fallback worked for real.** The primary source (matteason) stopped updating after its 2026-12-09 21:00 image; its file has kept the same ETag since 2026-12-09 23:47, and its repo has had no activity since August. Six hours later (2026-12-10 03:47) the feed switched to the composite on its own and has served it every hour since: 26 hours and counting, with no stale or rejected runs. It also bridged a shorter primary gap on 2026-12-09 18:47–19:47.
- **Tone curve frozen.** The curve is refitted only against a fresh primary, so it has been fixed since 2026-12-09 21:47. The composite's cloud fraction has drifted from 0.600 to 0.626 since then. That's within normal day-to-day change, but it can no longer be checked against the primary.
- **Run failures (GitHub, not in the table):** 14 of 56 workflow runs between 2026-12-08 22:47 and 2026-12-11 03:30 ended "failure":
  - 13 failed at the last step. They had already written state and the manifest, but reading back the public `manifest.json` got SiteGround's anti-bot captcha (HTTP 202 `SG-Captcha: challenge`) instead of JSON. The feed was correct; only that run's pruning was skipped. Fixed in `f4e76ab`: a captcha now gives a warning annotation, not a failure.
  - 1 (2026-12-10 13:47) couldn't reach the server over SSH. Nothing was published that hour; the next run caught up.
- **Triggering:** the SiteGround cron (`tools/dispatch.sh`, minute 47) started 52 of the 56 runs. GitHub's own schedule fired only 4 times in 55 hours, each one late; once it queued right behind a cron run (2026-12-09 05:47/05:48), which did no harm.

## Summary

- Runs recorded in state: 55 (the SSH failure above isn't recorded).
- Published: matteason 29, composite 26, stale 0.
- Composite accepted 55, rejected 0.
- Cloud fraction, composite minus primary: mean +0.002, mean absolute 0.010, range -0.025 to +0.024. The primary updates every 3 h, so part of the difference is time.
- Tone curve last fitted 2026-12-09T21:47:33Z against primary 2026120921 (raw composite mean 0.2573, primary mean 0.6018).

## Meteosat calibration (EUMETView greyscale → brightness temperature)

The WMS serves styled 8-bit grey (cold = bright). Fitted by quantile matching against the overlapping GOES-19 / Himawari-9 band-13 temperatures (`tools/calibrate_meteosat.py`, 2026-12-08 09:00 UTC):

| Layer | Satellite | BT (K) |
|---|---|---|
| `mtg_fd:ir105_hrfi` | Meteosat-12 | 304.531 -0.43382 × grey |
| `msg_iodc:ir108` | Meteosat-9 | 300.202 -0.33169 × grey |

## Hourly runs

| Run (UTC) | Published | Primary obs | Primary frac | Composite obs | Composite frac | Diff | Composite status / notes |
|---|---|---|---|---|---|---|---|
| 12-08 22:47 | matteason | 12-08 21:00 | 0.6059 | 12-08 22:15 | 0.5858 | -0.020 | ok |
| 12-08 23:47 | matteason | 12-08 21:00 | 0.6059 | 12-08 23:15 | 0.5942 | -0.012 | ok |
| 12-09 00:47 | matteason | 12-08 21:00 | 0.6059 | 12-09 00:15 | 0.5934 | -0.012 | ok |
| 12-09 01:47 | matteason | 12-08 21:00 | 0.6059 | 12-09 01:15 | 0.5965 | -0.009 | ok |
| 12-09 02:47 | matteason | 12-08 21:00 | 0.6059 | 12-09 02:15 | 0.5994 | -0.006 | ok |
| 12-09 03:47 | matteason | 12-09 03:00 | 0.6073 | 12-09 03:15 | 0.5989 | -0.008 | ok |
| 12-09 04:47 | matteason | 12-09 03:00 | 0.6073 | 12-09 04:20 | 0.5972 | -0.010 | ok |
| 12-09 05:47 | matteason | 12-09 03:00 | 0.6073 | 12-09 05:15 | 0.5976 | -0.010 | ok |
| 12-09 05:48 | matteason | 12-09 03:00 | 0.6073 | 12-09 05:15 | 0.5977 | -0.010 | ok |
| 12-09 06:47 | matteason | 12-09 03:00 | 0.6073 | 12-09 06:20 | 0.5966 | -0.011 | ok |
| 12-09 07:47 | matteason | 12-09 03:00 | 0.6073 | 12-09 07:15 | 0.5938 | -0.013 | ok |
| 12-09 08:47 | matteason | 12-09 06:00 | 0.6002 | 12-09 08:15 | 0.5924 | -0.008 | ok |
| 12-09 09:47 | matteason | 12-09 09:00 | 0.6129 | 12-09 09:15 | 0.5875 | -0.025 | ok |
| 12-09 10:47 | matteason | 12-09 09:00 | 0.6129 | 12-09 10:15 | 0.5909 | -0.022 | ok |
| 12-09 11:47 | matteason | 12-09 09:00 | 0.6129 | 12-09 11:15 | 0.5937 | -0.019 | ok |
| 12-09 12:47 | matteason | 12-09 12:00 | 0.5941 | 12-09 12:15 | 0.5815 | -0.013 | ok |
| 12-09 13:47 | matteason | 12-09 12:00 | 0.5941 | 12-09 13:15 | 0.5884 | -0.006 | ok |
| 12-09 14:47 | matteason | 12-09 12:00 | 0.5941 | 12-09 14:15 | 0.5957 | +0.002 | ok |
| 12-09 15:47 | matteason | 12-09 12:00 | 0.5941 | 12-09 15:15 | 0.5873 | -0.007 | ok |
| 12-09 16:47 | matteason | 12-09 12:00 | 0.5941 | 12-09 16:15 | 0.5956 | +0.002 | ok |
| 12-09 17:47 | matteason | 12-09 12:00 | 0.5941 | 12-09 17:15 | 0.6027 | +0.009 | ok |
| 12-09 18:47 | composite | 12-09 12:00 | 0.5941 | 12-09 18:15 | 0.5967 | +0.003 | ok |
| 12-09 19:47 | composite | 12-09 12:00 | 0.5941 | 12-09 19:15 | 0.6011 | +0.007 | ok |
| 12-09 20:47 | matteason | 12-09 18:00 | 0.6019 | 12-09 20:15 | 0.6052 | +0.003 | ok |
| 12-09 21:01 | matteason | 12-09 18:00 | 0.6019 | 12-09 20:30 | 0.607 | +0.005 | ok |
| 12-09 21:47 | matteason | 12-09 21:00 | 0.6019 | 12-09 21:15 | 0.6002 | -0.002 | ok |
| 12-09 22:47 | matteason | 12-09 21:00 | 0.6019 | 12-09 22:15 | 0.6025 | +0.001 | ok |
| 12-09 23:47 | matteason | 12-09 21:00 | 0.6019 | 12-09 23:15 | 0.6071 | +0.005 | ok |
| 12-10 00:47 | matteason | 12-09 21:00 | 0.6019 | 12-10 00:30 | 0.6053 | +0.003 | ok |
| 12-10 01:47 | matteason | 12-09 21:00 | 0.6019 | 12-10 01:15 | 0.6082 | +0.006 | ok |
| 12-10 02:47 | matteason | 12-09 21:00 | 0.6019 | 12-10 02:15 | 0.6102 | +0.008 | ok |
| 12-10 03:47 | composite | 12-09 21:00 | 0.6019 | 12-10 03:15 | 0.6119 | +0.010 | ok |
| 12-10 04:47 | composite | 12-09 21:00 | 0.6019 | 12-10 04:15 | 0.6127 | +0.011 | ok |
| 12-10 05:47 | composite | 12-09 21:00 | 0.6019 | 12-10 05:15 | 0.6119 | +0.010 | ok |
| 12-10 06:47 | composite | 12-09 21:00 | 0.6019 | 12-10 06:15 | 0.6158 | +0.014 | ok |
| 12-10 07:47 | composite | 12-09 21:00 | 0.6019 | 12-10 07:15 | 0.6129 | +0.011 | ok |
| 12-10 08:47 | composite | 12-09 21:00 | 0.6019 | 12-10 08:15 | 0.6108 | +0.009 | ok |
| 12-10 09:40 | composite | 12-09 21:00 | 0.6019 | 12-10 09:15 | 0.6058 | +0.004 | ok |
| 12-10 10:47 | composite | 12-09 21:00 | 0.6019 | 12-10 10:15 | 0.6058 | +0.004 | ok |
| 12-10 11:47 | composite | 12-09 21:00 | 0.6019 | 12-10 11:15 | 0.607 | +0.005 | ok |
| 12-10 12:47 | composite | 12-09 21:00 | 0.6019 | 12-10 12:15 | 0.5965 | -0.005 | ok |
| 12-10 14:47 | composite | 12-09 21:00 | 0.6019 | 12-10 14:15 | 0.6088 | +0.007 | ok |
| 12-10 15:47 | composite | 12-09 21:00 | 0.6019 | 12-10 15:15 | 0.6023 | +0.000 | ok |
| 12-10 16:47 | composite | 12-09 21:00 | 0.6019 | 12-10 16:15 | 0.609 | +0.007 | ok |
| 12-10 17:47 | composite | 12-09 21:00 | 0.6019 | 12-10 17:15 | 0.6147 | +0.013 | ok |
| 12-10 18:47 | composite | 12-09 21:00 | 0.6019 | 12-10 18:15 | 0.609 | +0.007 | ok |
| 12-10 19:47 | composite | 12-09 21:00 | 0.6019 | 12-10 19:15 | 0.6128 | +0.011 | ok |
| 12-10 20:47 | composite | 12-09 21:00 | 0.6019 | 12-10 20:30 | 0.6171 | +0.015 | ok |
| 12-10 21:47 | composite | 12-09 21:00 | 0.6019 | 12-10 21:15 | 0.6112 | +0.009 | ok |
| 12-10 22:47 | composite | 12-09 21:00 | 0.6019 | 12-10 22:15 | 0.615 | +0.013 | ok |
| 12-10 23:47 | composite | 12-09 21:00 | 0.6019 | 12-10 23:15 | 0.6204 | +0.018 | ok |
| 12-11 00:47 | composite | 12-09 21:00 | 0.6019 | 12-11 00:15 | 0.6184 | +0.016 | ok |
| 12-11 01:47 | composite | 12-09 21:00 | 0.6019 | 12-11 01:15 | 0.621 | +0.019 | ok |
| 12-11 02:47 | composite | 12-09 21:00 | 0.6019 | 12-11 02:15 | 0.6237 | +0.022 | ok |
| 12-11 03:30 | composite | 12-09 21:00 | 0.6019 | 12-11 03:00 | 0.6258 | +0.024 | ok |

## Side by side

Primary 2026120921 (observed 2026-12-09T21:00:00Z) on the left; composite on the right. Ticks on the composite mark where neighbouring satellites weigh equally (the middle of each blend zone).

The served composite for this hour (202612092115c) had already been pruned from `compare/` (it keeps 24). The right-hand image is a rebuild of that hour from the same satellite scenes (all five present, Meteosat 21:00, GOES and Himawari 21:10), with the tone curve fitted that hour and the current clear-sky background. Its cloud fraction is 0.604, against 0.600 for the original.

### What differs

- **Seams:** no line or step is visible at any blend zone (Indian Ocean, Pacific, Atlantic). Cloud edges run straight through the ticks.
- **Deep convection** (tropical clusters, the Indian Ocean cyclone): the composite renders these as larger, flatter white masses with less inner texture. The primary keeps more grey structure inside them.
- **Thin cirrus and low cloud** show more contrast in the composite: low cumulus fields are crisper and cirrus shows up a bit more.
- **Deserts at night** (Sahara, Arabia at 21:00 UTC): the primary paints them a bright haze that reads as thin cloud; the composite shows a mid grey. In daytime the opposite happens: hot desert is black in the composite and hazy grey in the primary.
- **Poles:** beyond 60° there's no geostationary data, so the composite fades to a smooth, even grey cap. The primary is close to white there, with some structure (it uses polar-orbiting data). This is the most visible difference on a whole-Earth view, especially over Antarctica.
- **Clear ocean:** the composite has true black clear sky; the primary keeps a faint haze floor.

![Whole map](composite-report/globe.jpg)

### GOES-19: Caribbean and South America

![GOES-19: Caribbean and South America](composite-report/goes19.jpg)

### GOES-18: eastern Pacific

![GOES-18: eastern Pacific](composite-report/goes18.jpg)

### Himawari-9: western Pacific and Australia

![Himawari-9: western Pacific and Australia](composite-report/himawari9.jpg)

### Meteosat-12: Africa and the Atlantic

![Meteosat-12: Africa and the Atlantic](composite-report/meteosat12.jpg)

### Meteosat-9: Indian Ocean

![Meteosat-9: Indian Ocean](composite-report/meteosat9.jpg)

### Seams over the Indian Ocean: Meteosat-12 | Meteosat-9 | Himawari-9

![Seams over the Indian Ocean: Meteosat-12 | Meteosat-9 | Himawari-9](composite-report/seam-indian.jpg)

### Seam over the Pacific: Himawari-9 | GOES-18

![Seam over the Pacific: Himawari-9 | GOES-18](composite-report/seam-pacific.jpg)

### North pole (to 55°)

![North pole (to 55°)](composite-report/pole-north.jpg)

### South pole (to 55°)

![South pole (to 55°)](composite-report/pole-south.jpg)

