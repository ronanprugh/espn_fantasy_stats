"""Team logos that browsers can't load straight from ESPN.

A logo an owner uploaded to ESPN lives on ESPN's image server, which doesn't
serve it to a page on another site: the browser has no ESPN sign-in to send
and no ESPN page as its referrer. The backend has the league's cookies, so
it fetches the image and passes it on (`fetch_logo`). Logos linked from
anywhere else load in the browser as before.

Only ESPN's image server is ever asked, so this can't be used to fetch
arbitrary URLs, and only real images (by their bytes) are passed on. Each
logo is kept in memory for a day; a failure is remembered for ten minutes, so
a missing logo isn't asked for on every page view.
"""

import datetime as dt
import ipaddress
from collections import OrderedDict
from urllib.parse import urljoin, urlsplit

import requests

from .espn_client import ESPN_TIMEOUT
from .power_rankings import image_type

ESPN_IMAGE_HOST = "mystique-api.fantasy.espn.com"
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 3
KEEP = dt.timedelta(days=1)
KEEP_FAILURE = dt.timedelta(minutes=10)
MAX_KEPT = 300

# What ESPN's own pages send along with an image request.
_HEADERS = {
    "Referer": "https://fantasy.espn.com/",
    "Accept": "image/avif,image/webp,image/png,image/*;q=0.8",
    "User-Agent": "Mozilla/5.0 (compatible; espn-fantasy-stats)",
}

# (league id, url) -> ((bytes, mime) or None for a failure, when fetched)
_kept: "OrderedDict[tuple[int, str], tuple[tuple[bytes, str] | None, dt.datetime]]" = OrderedDict()


def is_espn_hosted(url: str) -> bool:
    """Whether a logo URL is on ESPN's image server, so has to come through
    `fetch_logo`."""
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname == ESPN_IMAGE_HOST


def _allowed_redirect(url: str) -> bool:
    """ESPN may hand an image off to its storage: https, by name, never a
    bare IP address or a name on this machine."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not host or "." not in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        return True


def _download(url: str, espn_s2: str | None, swid: str | None) -> tuple[bytes, str] | None:
    cookies = {"espn_s2": espn_s2, "SWID": swid} if espn_s2 and swid else None
    for _ in range(MAX_REDIRECTS + 1):
        # ESPN's cookies go only to ESPN.
        host = urlsplit(url).hostname or ""
        jar = cookies if host == "espn.com" or host.endswith(".espn.com") else None
        r = requests.get(
            url, headers=_HEADERS, cookies=jar, timeout=ESPN_TIMEOUT, allow_redirects=False, stream=True
        )
        try:
            if r.is_redirect:
                url = urljoin(url, r.headers.get("Location", ""))
                if not _allowed_redirect(url):
                    return None
                continue
            if r.status_code != 200:
                return None
            data = b""
            for chunk in r.iter_content(64 * 1024):
                data += chunk
                if len(data) > MAX_BYTES:
                    return None
        finally:
            r.close()
        mime = image_type(data)
        return (data, mime) if mime else None
    return None


def fetch_logo(
    league_id: int, url: str, espn_s2: str | None, swid: str | None, now: dt.datetime | None = None
) -> tuple[bytes, str] | None:
    """The logo's bytes and type, or None if it isn't on ESPN's image server,
    can't be had, or isn't an image."""
    if not is_espn_hosted(url):
        return None
    now = now or dt.datetime.now(dt.timezone.utc)
    key = (league_id, url)
    hit = _kept.get(key)
    if hit is not None:
        value, at = hit
        if now - at < (KEEP if value else KEEP_FAILURE):
            _kept.move_to_end(key)
            return value
    try:
        value = _download(url, espn_s2, swid)
    except requests.RequestException:
        value = None
    _kept[key] = (value, now)
    _kept.move_to_end(key)
    while len(_kept) > MAX_KEPT:
        _kept.popitem(last=False)
    return value
