# Marble — design spec (v0.1, 2026-12-08)

A personal Android live wallpaper recreating Pixel's "Marvelous Marble" (Living Universe): Earth seen from space roughly above the user, with real clouds and lightning. Built to fix Google's failure mode: getting stuck on the default, unsynced cloud map.

## Decisions
- **Platform:** Android only (Kotlin, `WallpaperService`, OpenGL ES 3). iOS has no third-party live wallpapers.
- **Use:** personal, non-commercial, shared with a few friends as a sideloaded APK. No Play Store.
- **Project home:** `Claude Projects/Live Earth/` (local), GitHub repo `live-earth` (public). Marble is the first wallpaper in it; landmark scenes may follow.
- **Feed host:** `earth.activated.media` (the agency SiteGround account that hosts activated.media). Static files only. No processing on SiteGround. activated.media's auto-renew must stay on: the domain lapsed once before, and the feed would go dark with it.
- **Processing:** GitHub Actions in the public repo. Unlimited free minutes; credentials kept in repo secrets.
- **Workflow:** design in the claude.ai chat; build through handoffs to Claude Code.
- **Build order:** 1) cloud pipeline (done 2026-12-08), 2) backup cloud mosaic, 3) lightning pipeline, 4) Android wallpaper.

## Data sources
| Layer | Source | Refresh | Notes |
|---|---|---|---|
| Day surface | NASA Blue Marble Next Generation (12 monthly images) | bundled | Public domain. Seasonal snow and vegetation. |
| Night lights | NASA Black Marble | bundled | Public domain. |
| Clouds, primary | Matt Eason live-cloud-maps (`clouds.matteason.co.uk`), from EUMETSAT data | every 3 h | CC0. Must credit "Contains modified EUMETSAT data." Known issues: square holes when a satellite pass is missing; poles mirrored; **freezes** (archive test: half the 3 h slots unchanged, one image live for 111 h). |
| Clouds, backup (Handoff 02) | Own infrared mosaic: GOES-19 + GOES-18 (AWS), Himawari-9 (AWS), Meteosat-12 + Meteosat-9 IODC (EUMETView) | hourly | Used whenever the primary is over 6 h old or fails checks. Becomes primary if it proves better after a week side by side. |
| Lightning, Americas | NOAA GOES-18/19 GLM L2 LCFA (AWS `noaa-goes19`, `noaa-goes18`) | minutes | Free, no account. |
| Lightning, Europe/Africa/Atlantic | EUMETSAT Meteosat-12 Lightning Imager (LFL flashes) | minutes | Free EUMETSAT Data Store account (Aaron registers). |
| Lightning, Asia/Australia | none for now | — | Revisit with one paid global feed (e.g. Xweather) if needed; it would replace all lightning sources. |

Use infrared-based clouds so the night side still shows clouds.

## Look (from reference screenshots)
- **Lighting is physical.** Sun position comes from real astronomy, not art direction. The warm crescent sits on the west edge in the evening and on the east edge before dawn.
- **Day:** crisp white clouds, deep blue oceans with sun glint, natural land colour.
- **Twilight:** soft day/night line with a warm pink-orange band. Clouds in that band take the sunset colour.
- **Night:** oceans nearly black. City lights warm gold-orange. Clouds stay faintly visible, dim moonlit grey (start at about 10% of day brightness and tune).
- **Atmosphere rim:** thin. Blue-grey on the day side, warm on the twilight side.
- **Background:** sparse, static star field.

## Camera: a smooth 24-hour path
The framing changes gradually through the day, keyed to **local solar time**, so it follows the seasons. Keyframes below; interpolate smoothly (ease in and out) between them. All values are starting points to tune.

| Time (solar) | Distance | Framing | View centre vs user |
|---|---|---|---|
| Night (sunset +2 h → sunrise −2 h) | far | full globe, ~85% of screen width, slightly below centre (clears the clock/date widget) | ~15–20° west, ~5° south |
| Pre-dawn (sunrise −2 h → sunrise) | moving in | full globe, warm crescent on east edge | drifting toward user |
| Morning (sunrise → +3 h) | very close | huge globe cropped off one side; edge arcs across the screen; day/night line visible to the west | slightly east of user |
| Midday (solar noon ±2 h) | medium | large, near-full globe, fully lit | over user |
| Afternoon → dusk | pulling back | full globe; at sunset the day/night line crosses the user's region | ~10° west |

"User location" means city-level only (coarse location or a city picked in settings). No precise GPS. Each friend's phone uses its own location.

## Interaction
- **Page swipes** (`onOffsetsChanged`): slide the globe sideways and rotate it slightly, about ±15° across all pages.
- **Tilt** (rotation-vector sensor, low-pass filtered): a few degrees of parallax.
- **Unlock:** a short zoom-in (~600 ms, ease-out).
- Honour Android's animation-scale setting. Treat 0 as "no motion".

## Fixing Google's flaws
1. **Stuck clouds:** never fall back to a default map. The server publishes only checked images; the phone keeps the last good one. Settings shows the clouds' age ("Clouds: 2 h old").
2. **Polar holes (hard-edged dark circle):** above about |60°| latitude, fade smoothly into a soft, low-contrast cloud field. Never show an edge.
3. **Seams and patches (streaky bands, bright rectangles):** the server detects them and rejects the image or blends the area with the previous good image.

## Lightning on screen
- Show flashes from the last ~15 minutes as brief blooms inside the cloud layer, brightest on the night side.
- While the wallpaper is visible, replay that window compressed in time, so flashes happen while you're looking.

## Battery rules
- Animate only during unlock, page swipes and tilt. Cap at 30 fps.
- Otherwise draw a still frame, refreshed every 5 minutes as the sun moves.
- Stop all work when the wallpaper isn't visible.
- Sync: WorkManager every 60 min, using conditional requests (ETag), so unchanged files cost nothing.

## Feed contract (server → phone)
Base URL: `https://earth.activated.media/feed/`
- `manifest.json` — written last, after every file it points to is uploaded:
```json
{
  "version": 1,
  "generated_at": "2026-12-08T07:30:00Z",
  "clouds": {
    "observed_at": "2026-12-08T06:00:00Z",
    "files": {"8192": "clouds/2026120806-8192.webp", "4096": "clouds/2026120806-4096.webp", "2048": "clouds/2026120806-2048.webp"},
    "sha256": {"4096": "..."},
    "status": "ok",
    "source": "matteason",
    "note": ""
  },
  "lightning": {
    "window_start": "...", "window_end": "...",
    "file": "lightning/latest.json",
    "coverage": ["goes-east", "goes-west", "meteosat-li"]
  }
}
```
- `clouds/*.webp` — greyscale, equirectangular, 2:1; brightness = cloud opacity.
- `lightning/latest.json` — `[[lat, lon, seconds_before_window_end, intensity], ...]`.
- `status` is `ok` or `stale` (stale means no source passed its checks and the last good image was kept). `observed_at` is always the time of the image actually being served.
- `source` is `matteason` or `composite`. The phone treats both the same; it's for debugging and the settings screen.
- `/feed/` is excluded from SiteGround's proxy cache (or flushed after every publish).

## Credits (settings screen)
NASA Blue Marble and Black Marble · "Contains modified EUMETSAT data" · NOAA GOES imagery and GLM · JMA Himawari-9 (via NOAA) · live-cloud-maps by Matt Eason.

## Open items
- Tune camera keyframes against the reference screenshots (night 2:09 AM, dusk Nov 12, morning Nov 9, midday, evening India).
- Landmark scenes (Google Earth Studio, attribution required, non-commercial). Earth Studio access request pending. Later.
