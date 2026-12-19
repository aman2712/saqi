"""The website's chat channel: stateless requests, signed state, limits. No network."""

from __future__ import annotations

import io
from dataclasses import replace

import pytest
from conftest import SALT, Harness, meter_reading
from fastapi.testclient import TestClient
from PIL import Image

from saqi.bot.settings import Settings
from saqi.bot.store import phone_hash
from saqi.bot.web import (
    SAMPLE_REF,
    STATE_MAX_AGE_S,
    RateLimiter,
    StateError,
    create_web_app,
    pack_state,
    unpack_state,
)
from saqi.ec_reader import EcReading

ORIGIN = "https://site.example"


def jpeg(size: tuple[int, int] = (64, 32)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 200, 200)).save(buf, format="JPEG")
    return buf.getvalue()


class Page:
    """What site/js/live.js does: keep the token and send it back."""

    def __init__(self, h: Harness, limiter: RateLimiter | None = None) -> None:
        h.bot.sample_url = SAMPLE_REF
        settings = replace(Settings.from_env(), phone_salt=SALT)
        self.client = TestClient(create_web_app(settings, h.bot, limiter, [ORIGIN]))
        self.state = ""

    def post(self, text: str = "", photo: bytes | None = None, origin: str = ORIGIN):
        files = {"photo": ("p.jpg", photo, "image/jpeg")} if photo is not None else None
        return self.client.post("/chat", data={"text": text, "state": self.state}, files=files,
                                headers={"Origin": origin})

    def send(self, text: str = "", photo: bytes | None = None) -> dict:
        resp = self.post(text, photo)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        self.state = body["state"] or ""
        return body


@pytest.fixture
def page(h: Harness) -> Page:
    return Page(h)


def test_whole_conversation_without_server_storage(h: Harness, page: Page) -> None:
    assert page.send("hello")["stage"] == "lang"
    assert page.send("English")["stage"] == "farm"
    assert page.send("DEMO")["stage"] == "meter_first"
    sample = page.send("SAMPLE")
    assert sample["replies"][0]["sample"] is True
    h.meter.queue.append(meter_reading("48312"))
    body = page.send(photo=jpeg())
    assert body["stage"] == "confirm" and body["expects"] == "yes"
    assert body["reading"] == {"digits": "48312", "unit": "m3"} and body["advice"] is None
    assert "48,312" in body["replies"][0]["text"]
    assert not h.meter.paths[0].exists()  # the photo is deleted after reading
    assert page.send("YES")["stage"] == "ready"
    day = page.send("SIMULATE 41")
    assert "41" in day["replies"][0]["text"]
    assert day["advice"]["pumped_m3"] == 41 and day["advice"]["run_time_hours"] > 0
    assert int(day["reading"]["digits"]) == 48353
    assert page.send("EC")["expects"] == "ec_photo"
    h.ec.queue.append(EcReading(value_ds_m=6.0, display="6.00", unit="mS_cm", confidence=0.95,
                                issues=[], needs_retake=False))
    assert page.send(photo=jpeg())["expects"] == "yes"
    assert page.send("YES")["expects"] is None
    assert h.store.list_farms() == []  # nothing reached the bot's own database


def test_unit_question_offers_choices(h: Harness, page: Page) -> None:
    for text in ("hello", "English", "DEMO"):
        page.send(text)
    h.meter.queue.append(meter_reading("48312", unit=None))
    assert len(page.send(photo=jpeg())["replies"][0]["choices"]) == 3


def test_two_visitors_do_not_mix(h: Harness, page: Page) -> None:
    other = Page(h)
    page.send("hello")
    page.send("English")
    other.send("hello")
    assert page.send("DEMO")["stage"] == "meter_first"
    assert other.send("2")["lang"] == "ar"


def test_delete_clears_the_state(page: Page) -> None:
    page.send("hello")
    body = page.send("DELETE")
    assert body["state"] is None and body["stage"] is None


def test_edited_or_old_state_is_refused(page: Page) -> None:
    page.send("hello")
    page.state = "A" + page.state[1:]
    assert page.post("hi").status_code == 409
    for junk in ("junk", "é.é"):
        page.state = junk
        assert page.post("hi").status_code == 409
    token = pack_state({"stage": "farm"}, SALT, 1000.0)
    assert unpack_state(token, SALT, 1001.0)["stage"] == "farm"
    with pytest.raises(StateError):
        unpack_state(token, SALT, 1001.0 + STATE_MAX_AGE_S)
    with pytest.raises(StateError):
        unpack_state(token, "another-salt-0123456789", 1001.0)


def test_other_sites_are_refused_before_the_bot_runs(h: Harness, page: Page) -> None:
    assert page.post("hello", origin="https://evil.example").status_code == 403
    assert page.client.post("/chat", data={"text": "hello"}).status_code == 403
    ok = page.post("hello")
    assert ok.headers["access-control-allow-origin"] == ORIGIN


def test_bad_uploads_are_refused_before_the_reader(h: Harness, page: Page) -> None:
    assert page.post(photo=b"not an image").status_code == 415
    assert page.post(photo=b"x" * 4_000_001).status_code == 413
    assert page.post(photo=jpeg((6000, 5000))).status_code == 413
    assert page.post("x" * 501).status_code == 413
    assert page.post("  ").status_code == 400
    assert h.meter.paths == []


def test_rate_limits() -> None:
    now = [0.0]
    r = RateLimiter(per_minute=2, per_day=3, total_per_day=5, clock=lambda: now[0])
    assert [r.allow("a") for _ in range(3)] == [True, True, False]
    now[0] = 61
    assert [r.allow("a") for _ in range(2)] == [True, False]  # a's daily limit
    assert [r.allow("b"), r.allow("c"), r.allow("d")] == [True, True, False]  # process limit
    now[0] = 90_000
    assert r.allow("a")


def test_rate_limit_response(h: Harness) -> None:
    page = Page(h, RateLimiter(per_minute=1))
    page.send("hello")
    assert page.post("hello").status_code == 429


def test_web_sender_is_not_a_phone_number() -> None:
    assert phone_hash("web:123", SALT) != phone_hash("+123", SALT)
