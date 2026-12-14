"""End to end through the real webhook, with Twilio and the language model mocked.

consent -> language -> DEMO farm -> meter photo (a synthetic farm_bulk image, downloaded with
Basic auth, EXIF stripped, deleted after reading) -> YES -> SIMULATE 41 -> EC 7.2 ->
bad photo -> DELETE.
"""

from __future__ import annotations

import io
from functools import partial
from pathlib import Path

import httpx
import pytest
from conftest import SALT, FakeEcBackend, FakeEt0, FakeLLM, FakeMeterBackend, meter_reading
from fastapi.testclient import TestClient
from PIL import Image
from twilio.request_validator import RequestValidator

from eval.synthetic.generate import make_sample
from saqi.bot.app import create_app
from saqi.bot.conversation import Bot
from saqi.bot.media import downloaded_image
from saqi.bot.messenger import LogMessenger
from saqi.bot.settings import Settings
from saqi.bot.store import Store

TOKEN = "test-auth-token"
SID = "AC" + "0" * 32
PUBLIC = "https://saqi-test.example.com"
PHONE = "whatsapp:+999000000002"


def _jpeg_with_gps(img: Image.Image) -> bytes:
    exif = Image.Exif()
    exif[0x8825] = {2: (23.0, 8.0, 43.0), 4: (53.0, 47.0, 53.0)}  # GPSInfo
    exif[0x010F] = "PhoneMaker"
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


@pytest.fixture
def world(tmp_path: Path):
    farm_bulk = make_sample(42, 2, "farm_bulk")
    not_meter = make_sample(42, 3, "not_a_meter")
    media = {
        "/media/meter": _jpeg_with_gps(farm_bulk.image),
        "/media/notmeter": _jpeg_with_gps(not_meter.image),
    }
    downloads: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        downloads.append(request)
        if request.headers.get("authorization", "").startswith("Basic "):
            return httpx.Response(200, content=media[request.url.path],
                                  headers={"content-type": "image/jpeg"})
        return httpx.Response(401)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    store = Store(tmp_path / "bot.sqlite3")
    meter, llm, et0 = FakeMeterBackend(), FakeLLM(), FakeEt0()
    stripped: list[dict] = []
    original_read = meter.read

    def read_and_inspect(path):
        with Image.open(path) as im:
            stripped.append(dict(im.getexif()))
        return original_read(path)

    meter.read = read_and_inspect  # type: ignore[method-assign]
    bot = Bot(store=store, salt=SALT, meter_backend=meter, ec_backend=FakeEcBackend(),
              open_image=partial(downloaded_image, auth=(SID, TOKEN), max_bytes=10_000_000,
                                 client=http),
              llm=llm, et0_fetch=et0)
    settings = Settings(
        twilio_account_sid=SID, twilio_auth_token=TOKEN, twilio_whatsapp_from="whatsapp:+1415",
        phone_salt=SALT, public_base_url=PUBLIC, validate_signature=True, send_mode="log",
        db_path=tmp_path / "bot.sqlite3", bot_model="fake", bot_effort="low", llm_enabled=True,
        llm_replies=True, phrase_timeout_s=1, extract_timeout_s=1, delete_twilio_media=False,
        max_media_bytes=10_000_000)
    messenger = LogMessenger()
    app = create_app(settings, bot=bot, messenger=messenger, store=store)
    client = TestClient(app)
    validator = RequestValidator(TOKEN)
    counter = {"n": 0}

    def send(body: str = "", media_path: str | None = None, sign: bool = True,
             sid: str | None = None) -> list[str]:
        counter["n"] += 1
        params = {"From": PHONE, "To": "whatsapp:+14155238886", "Body": body,
                  "MessageSid": sid or f"SM{counter['n']:032d}", "NumMedia": "0"}
        if media_path:
            params |= {"NumMedia": "1", "MediaUrl0": f"https://api.twilio.com{media_path}",
                       "MediaContentType0": "image/jpeg"}
        url = PUBLIC + "/twilio/whatsapp"
        headers = {"X-Twilio-Signature": validator.compute_signature(url, params) if sign
                   else "bad"}
        before = len(messenger.sent)
        resp = client.post("/twilio/whatsapp", data=params, headers=headers)
        if resp.status_code != 200:
            return [f"HTTP {resp.status_code}"]
        assert resp.text == '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'
        return [m["text"] for m in messenger.sent[before:]]

    yield {"send": send, "store": store, "meter": meter, "farm_bulk": farm_bulk,
           "stripped": stripped, "downloads": downloads, "messenger": messenger, "llm": llm}
    store.close()


def test_full_demo_flow(world) -> None:
    send, store, meter = world["send"], world["store"], world["meter"]

    r = send("Hi")
    assert "student prototype for Tatweer Hackathon" in r[0] and "English" in r[1]
    r = send("1")
    assert "English it is" in r[0] and "DEMO" in r[1]
    r = send("DEMO")
    assert "simulated farm using real Liwa weather" in r[0]

    # meter photo: the synthetic farm-bulk image, as the reader would read it
    raw = world["farm_bulk"].raw_digits
    meter.queue.append(meter_reading(raw))
    r = send(media_path="/media/meter")
    value = int(raw)
    assert r == [f"I read *{value:,} m³*. Correct? Reply YES or send a new photo."]
    assert world["downloads"][-1].headers["authorization"].startswith("Basic ")
    assert world["stripped"] == [{}]  # EXIF (incl. GPS) gone before the reader saw it
    assert not meter.paths[-1].exists()  # and the file is deleted afterwards

    r = send("YES")
    assert f"*{value:,} m³*" in r[0]

    r = send("SIMULATE 41")
    assert "(simulated day)" in r[0] and "*3 h 24 min*" in r[0] and "*20%*" in r[0]

    r = send("EC 7.2")
    assert "*7.2 dS/m*" in r[0] and "*76%*" in r[0]

    meter.queue.append(meter_reading(None, 0.1, ["not_a_meter"]))
    r = send(media_path="/media/notmeter")
    assert "doesn't look like a water meter" in r[0]

    farm_id = store.list_farms()[0].id
    kinds = [row["type"] for row in store.events(farm_id)]
    for k in ("consent_shown", "reading_pending", "reading_confirmed", "simulated_day",
              "ec_set", "retake_requested"):
        assert k in kinds, k
    msgs = store.messages(farm_id)
    assert [m["text"] for m in msgs if m["kind"] == "image"] == ["[photo]", "[photo]"]
    assert all(m["latency_ms"] is not None for m in msgs if m["direction"] == "out")

    r = send("DELETE")
    assert "All your data is deleted" in r[0]
    for table in ("farms", "readings", "messages"):
        assert store.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"] == 0


def test_bad_signature_rejected(world) -> None:
    assert world["send"]("Hi", sign=False) == ["HTTP 403"]
    assert world["store"].list_farms() == []


def test_twilio_retry_is_processed_once(world) -> None:
    send = world["send"]
    assert len(send("Hi", sid="SM_RETRY")) == 2
    assert send("Hi", sid="SM_RETRY") == []  # same MessageSid again: acknowledged, not re-run


def test_dispatcher_dedupes_message_sids() -> None:
    from saqi.bot.app import Dispatcher
    from saqi.bot.conversation import Inbound

    d = Dispatcher(bot=None, messenger=LogMessenger(), store=None)  # type: ignore[arg-type]
    assert d.accept(Inbound(phone="p", message_sid="SM1"))
    assert not d.accept(Inbound(phone="p", message_sid="SM1"))
    assert d.accept(Inbound(phone="p", message_sid="SM2"))


def test_meter_photo_pipeline_uses_real_twilio_like_redirect(tmp_path: Path) -> None:
    """Basic auth goes to Twilio only; the redirected storage request carries no credentials."""
    seen: list[httpx.Request] = []
    img = io.BytesIO()
    Image.new("RGB", (40, 20)).save(img, format="PNG")

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "api.twilio.com":
            return httpx.Response(307, headers={"location": "https://media.storage.example/x"})
        return httpx.Response(200, content=img.getvalue())

    http = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    with downloaded_image("https://api.twilio.com/m", (SID, TOKEN), 10_000, client=http) as p:
        assert p.exists() and p.suffix == ".png"
        kept = p
    assert not kept.exists()
    assert "authorization" in seen[0].headers
    assert "authorization" not in seen[1].headers
