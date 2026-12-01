"""Team logos uploaded to ESPN, passed on by the backend (app/logos.py): only
ESPN's image server is asked, ESPN's cookies go only to ESPN, and only real
images come back."""

import datetime as dt

import pytest

from app import logos
from app.models import League
from tests.test_league_access import PNG, db, espn, signed_in  # noqa: F401  (fixtures)

LOGO = "https://mystique-api.fantasy.espn.com/apis/v1/domains/lm/images/abc123"


class FakeResponse:
    def __init__(self, status=200, body=b"", location=None):
        self.status_code = status
        self._body = body
        self.headers = {"Location": location} if location else {}
        self.is_redirect = location is not None

    def iter_content(self, size):
        yield self._body

    def close(self):
        pass


@pytest.fixture
def espn_images(monkeypatch):
    """Answers by URL, and every request made: (url, cookies, headers)."""
    state = {"answers": {}, "calls": []}

    def get(url, headers=None, cookies=None, **kw):
        state["calls"].append((url, cookies, headers))
        return state["answers"].get(url, FakeResponse(404))

    monkeypatch.setattr(logos.requests, "get", get)
    logos._kept.clear()
    yield state
    logos._kept.clear()


def test_only_espns_image_server_is_asked(espn_images):
    assert logos.fetch_logo(77, "https://example.com/logo.png", "s2", "{swid}") is None
    assert logos.fetch_logo(77, "http://mystique-api.fantasy.espn.com/x", "s2", "{swid}") is None
    assert espn_images["calls"] == []


def test_a_logo_is_fetched_with_the_leagues_cookies_and_kept(espn_images):
    espn_images["answers"][LOGO] = FakeResponse(body=PNG)
    assert logos.fetch_logo(77, LOGO, "s2", "{swid}") == (PNG, "image/png")
    assert logos.fetch_logo(77, LOGO, "s2", "{swid}") == (PNG, "image/png")
    [(url, cookies, headers)] = espn_images["calls"]  # the second came from memory
    assert cookies == {"espn_s2": "s2", "SWID": "{swid}"}
    assert headers["Referer"] == "https://fantasy.espn.com/"


def test_a_failure_is_asked_again_after_ten_minutes(espn_images):
    now = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    assert logos.fetch_logo(77, LOGO, None, None, now=now) is None
    assert logos.fetch_logo(77, LOGO, None, None, now=now + dt.timedelta(minutes=5)) is None
    espn_images["answers"][LOGO] = FakeResponse(body=PNG)
    assert logos.fetch_logo(77, LOGO, None, None, now=now + dt.timedelta(minutes=11)) == (PNG, "image/png")
    assert len(espn_images["calls"]) == 2


def test_anything_but_an_image_is_refused(espn_images):
    espn_images["answers"][LOGO] = FakeResponse(body=b"<html><script>alert(1)</script></html>")
    assert logos.fetch_logo(77, LOGO, "s2", "{swid}") is None


def test_an_oversized_image_is_refused(espn_images):
    espn_images["answers"][LOGO] = FakeResponse(body=PNG + b"\x00" * logos.MAX_BYTES)
    assert logos.fetch_logo(77, LOGO, "s2", "{swid}") is None


def test_a_handoff_to_storage_gets_no_espn_cookies(espn_images):
    stored = "https://storage.example.net/logo.png"
    espn_images["answers"][LOGO] = FakeResponse(302, location=stored)
    espn_images["answers"][stored] = FakeResponse(body=PNG)
    assert logos.fetch_logo(77, LOGO, "s2", "{swid}") == (PNG, "image/png")
    assert [(u, c) for u, c, _ in espn_images["calls"]] == [(LOGO, {"espn_s2": "s2", "SWID": "{swid}"}), (stored, None)]


@pytest.mark.parametrize("target", ["http://storage.example.net/a.png", "https://10.0.0.1/a.png", "https://localhost/a.png"])
def test_a_handoff_anywhere_unsafe_is_not_followed(espn_images, target):
    espn_images["answers"][LOGO] = FakeResponse(302, location=target)
    assert logos.fetch_logo(77, LOGO, "s2", "{swid}") is None
    assert len(espn_images["calls"]) == 1


def test_the_endpoint_serves_only_espn_logos_as_images(db, espn, espn_images):  # noqa: F811
    db.add(League(user_id=1, espn_league_id=77, display_name="L", access_verified_at=dt.datetime(2026, 1, 1)))
    db.commit()
    client = signed_in()
    espn_images["answers"][LOGO] = FakeResponse(body=PNG)

    ok = client.get("/api/leagues/77/logo", params={"url": LOGO})
    assert ok.status_code == 200 and ok.content == PNG
    assert ok.headers["content-type"] == "image/png"
    assert ok.headers["cache-control"] == "private, max-age=86400"
    assert "sandbox" in ok.headers["content-security-policy"]

    assert client.get("/api/leagues/77/logo", params={"url": "https://example.com/a.png"}).status_code == 400
    missing = LOGO + "-gone"
    assert client.get("/api/leagues/77/logo", params={"url": missing}).status_code == 404
    # Only for a league in your account.
    assert client.get("/api/leagues/78/logo", params={"url": LOGO}).status_code == 404
