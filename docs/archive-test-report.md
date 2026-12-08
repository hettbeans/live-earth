# Archive test report: cloud checks

- Frames: 222 slots, 2026-11-09 to 2026-12-06 21:00 UTC (source: archive 2K stills).
- Unchanged (same image as the slot before; live job sees a 304 and publishes nothing): **112** (50%).
- Longest freeze: one image stayed live for **111 h** (11 Nov 09:00 to 15 Nov 21:00).
- New images checked: **110**. Rejected: **2**.
- Accepted with small defects patched from the previous image: 28.
- Frames with seam rows blended: 26.
- Cloud fraction 60S-60N: min 0.579, median 0.608, max 0.725; largest change between new images 0.123.

## Rejected images

| Slot (UTC) | Reason |
|---|---|
| 2026-12-03 18:00 | streaks cover 9267 sq deg (max 100); largest: streak 3890 sq deg within 32x165 deg at 17N-15S, 121E-75W; banding: 378 seam rows (max 20) |
| 2026-12-03 21:00 | streaks cover 2191 sq deg (max 100); largest: streak 749 sq deg within 39x22 deg at 25N-14S, 120E-142E; banding: 108 seam rows (max 20) |

![2026-12-03 18:00 rejected](archive-test/rejected_20261203_1800.jpg)
![2026-12-03 21:00 rejected](archive-test/rejected_20261203_2100.jpg)

Red boxes: streak areas that caused the rejection. Yellow: small areas that would be patched.

## Accepted images with patched defects

- 2026-11-09 00:00: 1 seam rows (0.015% of map)
- 2026-11-10 00:00: streak 6 sq deg within 1x4 deg at 60N-59N, 21W-17W (0.032% of map)
- 2026-11-10 15:00: 1 seam rows (0.015% of map)
- 2026-11-11 06:00: streak 6 sq deg within 1x4 deg at 14N-13N, 69E-73E (0.032% of map)
- 2026-11-18 00:00: streak 8 sq deg within 3x4 deg at 51S-53S, 90E-94E; 1 seam rows (0.06% of map)
- 2026-11-18 06:00: 1 seam rows (0.015% of map)
- 2026-11-18 15:00: streak 8 sq deg within 1x6 deg at 58S-59S, 59W-53W; 1 seam rows (0.054% of map)
- 2026-11-18 18:00: streak 8 sq deg within 1x6 deg at 58S-59S, 59W-53W (0.039% of map)
- 2026-11-19 21:00: streak 6 sq deg within 1x4 deg at 49S-51S, 46W-42W (0.032% of map)
- 2026-11-20 00:00: streak 8 sq deg within 3x4 deg at 49S-52S, 46W-42W (0.045% of map)
- 2026-11-20 03:00: streak 18 sq deg within 1x13 deg at 49S-51S, 52W-39W (0.075% of map)
- 2026-11-20 21:00: 1 seam rows (0.015% of map)
- 2026-11-21 03:00: streak 8 sq deg within 3x4 deg at 44S-46S, 90E-94E (0.045% of map)
- 2026-11-22 00:00: streak 14 sq deg within 3x7 deg at 46S-49S, 87E-94E (0.066% of map)
- 2026-11-22 03:00: streak 8 sq deg within 3x3 deg at 46S-49S, 91E-94E; 1 seam rows (0.05% of map)
- 2026-11-22 18:00: 1 seam rows (0.015% of map)
- 2026-11-23 00:00: 1 seam rows (0.015% of map)
- 2026-11-23 15:00: 1 seam rows (0.015% of map)
- 2026-11-24 00:00: 1 seam rows (0.015% of map)
- 2026-11-24 06:00: 2 seam rows (0.031% of map)
- 2026-11-25 03:00: streak 6 sq deg within 1x4 deg at 51S-52S, 86E-90E (0.032% of map)
- 2026-11-25 12:00: streak 10 sq deg within 1x7 deg at 52S-53S, 170W-163W (0.046% of map)
- 2026-11-25 15:00: streak 6 sq deg within 1x4 deg at 51S-52S, 162W-158W (0.032% of map)
- 2026-11-26 00:00: streak 6 sq deg within 1x4 deg at 44S-45S, 89E-93E; streak 6 sq deg within 3x4 deg at 52S-55S, 166W-162W (0.077% of map)
- 2026-11-26 03:00: streak 8 sq deg within 1x6 deg at 44S-45S, 87E-93E (0.039% of map)
- 2026-11-26 06:00: 1 seam rows (0.015% of map)
- 2026-11-27 00:00: streak 8 sq deg within 3x6 deg at 48S-51S, 89E-94E (0.055% of map)
- 2026-11-27 06:00: streak 6 sq deg within 1x4 deg at 60N-59N, 42W-38W; 1 seam rows (0.047% of map)
- 2026-11-27 12:00: streak 6 sq deg within 1x4 deg at 60N-59N, 42W-38W (0.032% of map)
- 2026-11-27 15:00: 1 seam rows (0.015% of map)
- 2026-11-27 21:00: 1 seam rows (0.015% of map)
- 2026-11-30 00:00: streak 8 sq deg within 1x6 deg at 42S-44S, 90E-96E; 1 seam rows (0.054% of map)
- 2026-11-30 03:00: streak 8 sq deg within 1x6 deg at 42S-44S, 90E-96E (0.039% of map)
- 2026-11-30 06:00: 1 seam rows (0.015% of map)
- 2026-12-01 03:00: streak 6 sq deg within 1x4 deg at 49S-51S, 87E-91E (0.032% of map)
- 2026-12-01 12:00: streak 6 sq deg within 1x4 deg at 55N-53N, 173E-177E (0.032% of map)
- 2026-12-01 21:00: 1 seam rows (0.015% of map)
- 2026-12-03 00:00: 1 seam rows (0.015% of map)
- 2026-12-04 03:00: streak 30 sq deg within 4x13 deg at 45S-49S, 83E-96E; streak 6 sq deg within 3x4 deg at 51S-53S, 84E-89E (0.179% of map)
- 2026-12-04 18:00: streak 8 sq deg within 1x6 deg at 30S-31S, 46W-41W; 1 seam rows (0.054% of map)
- 2026-12-04 21:00: streak 6 sq deg within 1x4 deg at 30S-31S, 46W-42W (0.032% of map)
- 2026-12-05 00:00: streak 6 sq deg within 1x4 deg at 20N-18N, 21W-17W; streak 10 sq deg within 1x7 deg at 28S-30S, 46W-39W (0.078% of map)
- 2026-12-05 06:00: 1 seam rows (0.015% of map)
- 2026-12-06 00:00: streak 6 sq deg within 3x3 deg at 51S-53S, 87E-90E; 1 seam rows (0.05% of map)
- 2026-12-06 18:00: 1 seam rows (0.015% of map)

## Unchanged slots

11-09 03, 11-09 06, 11-09 09, 11-09 12, 11-09 15, 11-09 18, 11-09 21, 11-10 03, 11-10 18, 11-10 21, 11-11 00, 11-11 03, 11-11 09, 11-11 12, 11-11 15, 11-11 21, 11-12 00, 11-12 03, 11-12 06, 11-12 09, 11-12 12, 11-12 15, 11-12 18, 11-12 21, 11-13 00, 11-13 03, 11-13 06, 11-13 09, 11-13 12, 11-13 15, 11-13 18, 11-13 21, 11-14 00, 11-14 03, 11-14 06, 11-14 09, 11-14 12, 11-14 15, 11-14 18, 11-14 21, 11-15 00, 11-15 03, 11-15 06, 11-15 09, 11-15 12, 11-15 15, 11-15 18, 11-16 00, 11-16 03, 11-16 06, 11-16 09, 11-16 12, 11-16 15, 11-16 21, 11-17 00, 11-17 03, 11-17 06, 11-17 09, 11-17 12, 11-17 18, 11-19 00, 11-19 03, 11-19 06, 11-19 09, 11-19 12, 11-19 18, 11-20 09, 11-20 12, 11-20 15, 11-20 18, 11-21 00, 11-21 06, 11-21 09, 11-21 18, 11-22 06, 11-22 09, 11-22 12, 11-23 09, 11-23 21, 11-24 15, 11-25 09, 11-27 03, 11-27 09, 11-28 09, 11-28 15, 11-29 00, 11-29 03, 11-29 06, 11-29 09, 11-29 15, 11-30 09, 11-30 15, 11-30 18, 12-01 06, 12-01 09, 12-01 15, 12-01 18, 12-02 03, 12-02 09, 12-02 15, 12-03 03, 12-03 06, 12-03 09, 12-04 00, 12-05 03, 12-05 09, 12-05 12, 12-06 03, 12-06 06, 12-06 09, 12-06 12, 12-06 15

## Findings (2026-12-08)

- **Biggest risk is upstream freezes, not bad images.** Half the slots repeated the previous image; one froze for 111 h. The job keeps serving the last good image and flips `status` to `stale` once it is over 6 h old. If freezes bother you on the phone, that is the trigger for phase 2 (own mosaic).
- **Defects seen are streaks, not holes.** Missing satellite data shows up as horizontally smeared bands (whole globe on 3 Dec 18:00; the Himawari sector on 3 Dec 21:00, repeated at 4 Dec 00:00). Small recurring streaks sit near 50S along satellite overlap edges (~90E, ~45W) and are patched from the previous image.
- **No zero-opacity rectangles in these 4 weeks.** Exact zeros are common but are warm deserts (Sahara, Arabia, Australia). The hole check uses straight hard edges with a corner; natural edges never exceeded 1.8 deg. Not tuned on real holes, because none occurred.
- **Thresholds:** streak areas of 100 sq deg or more, holes of 3 x 3 deg or more, or 20+ seam rows cause a rejection. Seams are rows whose jump clearly beats the rows either side across an 11.25 deg tile; good frames showed at most 2.
- The archive is 2K stills; the live job checks a 2K box-downsample of the 8K image, so the same thresholds apply (gradient statistics agree within ~10%).
