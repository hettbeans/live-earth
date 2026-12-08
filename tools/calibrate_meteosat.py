"""Fit grey -> brightness temperature for the EUMETView Meteosat layers.

EUMETView serves rendered 8-bit images, not temperatures. We fit a linear map
by matching the value distributions (quantiles) against a calibrated
neighbour in the overlap zone at the same nominal time:
  Meteosat-12 (0 deg)    vs GOES-19   over the Atlantic / South America
  Meteosat-9  (45.5 E)   vs Himawari-9 over the eastern Indian Ocean
Quantile matching is used instead of pixel pairs because the scans differ by
a few minutes and the viewing angles differ (parallax), so individual pixels
don't line up, but the distributions of a large shared area do.

  python -m tools.calibrate_meteosat [YYYY-mm-ddTHH:MM]   (needs network)
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

import numpy as np

from pipeline.composite import geo, sources

W = 8192
PAIRS = {
    # meteosat, reference, box (lat_s, lat_n, lon_w, lon_e)
    "meteosat12": ("goes19", (-45.0, 45.0, -50.0, -30.0)),
    "meteosat9": ("himawari9", (-45.0, 45.0, 85.0, 100.0)),
}
Q = np.linspace(2, 98, 49)


def reference(name: str, t: datetime) -> sources.Scene:
    if name.startswith("goes"):
        key = sources.newest_goes(name, t + timedelta(minutes=5))
        return sources.read_goes(name, key)
    keys = sources.newest_himawari(t + timedelta(minutes=5))
    return sources.read_himawari(keys)


def main() -> None:
    t = datetime.fromisoformat(sys.argv[1]).replace(tzinfo=timezone.utc) if len(sys.argv) > 1 else None
    for met, (ref, (s, n, w, e)) in PAIRS.items():
        layer = sources.METEOSAT[met][0]
        tt = t or sources.wms_latest(layer)
        sc = sources.read_meteosat(met, tt, W, raw=True)
        r = reference(ref, tt)
        lat, lon = geo.grid(W)
        rows = np.nonzero((lat >= s) & (lat <= n))[0]
        cols = np.nonzero((lon >= w) & (lon <= e))[0]
        la, lo = np.meshgrid(lat[rows], lon[cols], indexing="ij")
        grey = sc.sample(la, lo)
        bt = r.sample(la, lo)
        ok = np.isfinite(grey) & np.isfinite(bt)
        corr = np.corrcoef(grey[ok], bt[ok])[0, 1]
        # bright grey = cold cloud on these layers: match ascending grey to descending BT
        gq = np.percentile(grey[ok], Q if corr > 0 else Q[::-1])
        bq = np.percentile(bt[ok], Q)
        b, a = np.polyfit(gq, bq, 1)
        resid = bq - (a + b * gq)
        print(f"{met}: scene {tt:%Y-%m-%d %H:%M}, ref {ref} {r.time:%H:%M}, {ok.sum()} px")
        print(f"  BT = {a:.3f} + {b:.5f} * grey   (quantile fit; max residual {np.abs(resid).max():.2f} K, "
              f"pixel correlation {corr:+.3f})")
        for p, g_, b_ in zip(Q[::8], gq[::8], bq[::8]):
            print(f"    p{p:4.0f}: grey {g_:6.1f}  ref {b_:6.1f} K  fit {a + b * g_:6.1f} K")


if __name__ == "__main__":
    main()
