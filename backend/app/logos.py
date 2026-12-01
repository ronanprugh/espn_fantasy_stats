"""Team logos that browsers can't load straight from ESPN.

A logo an owner uploaded to ESPN lives on ESPN's image server, which doesn't
serve it to a page on another site. The backend has the league's cookies, so
it fetches the image the way a browser on ESPN's own site would and passes it
on (`fetch_logo`). Logos linked from anywhere else load in the browser as
before.

Only ESPN's image server is ever asked, so this can't be used to fetch
arbitrary URLs, and only real images (by their bytes) are passed on. Each
logo is kept in memory for a day; a failure is remembered for ten minutes, so
a missing logo isn't asked for on every page view. A failure says why
(`LogoUnavailable`), since nothing else shows what ESPN answered.
"""

import datetime as dt
import ipaddress
import logging
from collections import OrderedDict
from urllib.parse import urljoin, urlsplit

import requests

from .espn_client import ESPN_TIMEOUT
from .power_rankings import image_type

log = logging.getLogger(__name__)

ESPN_IMAGE_HOST = "mystique-api.fantasy.espn.com"
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 3
KEEP = dt.timedelta(days=1)
KEEP_FAILURE = dt.timedelta(minutes=10)
MAX_KEPT = 300

# What a browser on ESPN's own site sends along with an image request. A
# browser's User-Agent, since ESPN's edge may turn away anything else.
_HEADERS = {
    "Referer": "https://fantasy.espn.com/",
    "Origin": "https://fantasy.espn.com",
    "Accept": "image/webp,image/png,image/jpeg,image/gif,image/*;q=0.8,*/*;q=0.5",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    ),
}


class LogoUnavailable(Exception):
    """The logo couldn't be had; the message says why, for the API's answer."""


# (league id, url) -> ((bytes, mime) or the failure's reason, when fetched)
_kept: "OrderedDict[tuple[int, str], tuple[tuple[bytes, str] | str, dt.datetime]]" = OrderedDict()


def is_espn_hosted(url: str) -> bool:
    """Whether a logo URL is on ESPN's image server, so has to come through
    `fetch_logo`."""
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname == ESPN_IMAGE_HOST


def logo_type(data: bytes) -> str | None:
    """The image's MIME type from its bytes: what power rankings images may
    be (PNG, JPEG, GIF, WebP), plus AVIF, which browsers show as a logo."""
    if data[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    return image_type(data)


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


def _download(url: str, espn_s2: str | None, swid: str | None) -> tuple[bytes, str]:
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
                    raise LogoUnavailable(f"ESPN sent it on to {urlsplit(url).hostname or 'nowhere'}, which isn't followed")
                continue
            if r.status_code != 200:
                raise LogoUnavailable(f"ESPN answered HTTP {r.status_code}")
            data = b""
            for chunk in r.iter_content(64 * 1024):
                data += chunk
                if len(data) > MAX_BYTES:
                    raise LogoUnavailable("the image is over 2 MB")
            sent_as = r.headers.get("Content-Type") or "no type"
        finally:
            r.close()
        mime = logo_type(data)
        if mime is None:
            raise LogoUnavailable(f"ESPN sent {sent_as} ({len(data)} bytes), not a PNG, JPEG, GIF, WebP or AVIF image")
        return data, mime
    raise LogoUnavailable("ESPN redirected it too many times")


def fetch_logo(
    league_id: int, url: str, espn_s2: str | None, swid: str | None, now: dt.datetime | None = None
) -> tuple[bytes, str]:
    """The logo's bytes and type. Raises LogoUnavailable, saying why, if it
    isn't on ESPN's image server, can't be had, or isn't an image."""
    if not is_espn_hosted(url):
        raise LogoUnavailable("only logos on ESPN's image server come through here")
    now = now or dt.datetime.now(dt.timezone.utc)
    key = (league_id, url)
    hit = _kept.get(key)
    if hit is not None:
        value, at = hit
        if now - at < (KEEP_FAILURE if isinstance(value, str) else KEEP):
            _kept.move_to_end(key)
            if isinstance(value, str):
                raise LogoUnavailable(value)
            return value
    try:
        value = _download(url, espn_s2, swid)
    except LogoUnavailable as e:
        value = str(e)
    except requests.RequestException as e:
        value = f"couldn't reach ESPN ({type(e).__name__})"
    _kept[key] = (value, now)
    _kept.move_to_end(key)
    while len(_kept) > MAX_KEPT:
        _kept.popitem(last=False)
    if isinstance(value, str):
        log.warning("Team logo %s for league %s: %s", url, league_id, value)
        raise LogoUnavailable(value)
    return value
