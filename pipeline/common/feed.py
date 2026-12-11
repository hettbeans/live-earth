"""Feed contract helpers (see docs/marble-design-spec.md, "Feed contract")."""
from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime, timezone

BASE_URL = "https://earth.activated.media/feed/"
DOMAIN = "earth.activated.media"
MANIFEST_VERSION = 1
# On-disk names. feed/.htaccess rewrites /feed/manifest.json and /feed/state.json to
# these, because SiteGround nginx serves real *.json files itself (180-day cache, no CORS).
MANIFEST_FILE = "manifest.live"
STATE_FILE = "state.live"


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def dumps(obj: dict) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode()


def new_manifest(old: dict | None, clouds: dict) -> dict:
    """Manifest with a new clouds section; the lightning section, if any, is kept."""
    m = {"version": MANIFEST_VERSION, "generated_at": iso(now()), "clouds": clouds}
    if old and isinstance(old.get("lightning"), dict):
        m["lightning"] = old["lightning"]
    return m


def live_manifest() -> tuple[dict | None, dict]:
    """GET the public manifest.json -> (json or None, headers)."""
    req = urllib.request.Request(BASE_URL + "manifest.json", headers={"User-Agent": "feed-check/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            hdrs = {k.lower(): v for k, v in r.headers.items()}
            body = r.read()
            if "sg-captcha" in hdrs:   # SiteGround anti-bot page (HTTP 202), not the feed
                return None, hdrs
            return json.loads(body), hdrs
    except Exception as e:  # noqa: BLE001
        return None, {"error": str(e)}


def verify_live(remote, expected_generated_at: str, tries: int = 4) -> dict:
    """Confirm the public URL serves the manifest just written (not a cached copy).
    Flushes SiteGround's cache between tries. Returns the final headers.

    If every try gets SiteGround's anti-bot captcha (it challenges some datacenter
    IPs, including GitHub's runners), the public copy can't be read from here: the
    manifest is already written and checked on the server, so this only warns."""
    hdrs: dict = {}
    for i in range(tries):
        m, hdrs = live_manifest()
        if m and m.get("generated_at") == expected_generated_at:
            return hdrs
        remote.flush_cache(DOMAIN)
        time.sleep(5 * (i + 1))
    if "sg-captcha" in hdrs:
        print(f"::warning::public manifest.json not verified: SiteGround anti-bot challenged this "
              f"runner ({hdrs.get('sg-captcha')}) on all {tries} tries")
        return hdrs
    raise RuntimeError(f"public manifest.json is not the one just written "
                       f"(x-proxy-cache={hdrs.get('x-proxy-cache')}, headers={hdrs})")
