"""The Telegram adapter, with the Bot API mocked: same bot, same flow, no network."""

from __future__ import annotations

import io
import json
import logging
from urllib.parse import parse_qs

import httpx
import pytest
from conftest import SALT, Harness, meter_reading
from PIL import Image

from saqi.bot.conversation import Reply
from saqi.bot.store import phone_hash
from saqi.bot.telegram import (
    SAMPLE_REF,
    Poller,
    TelegramApi,
    TelegramError,
    TelegramMessenger,
    normalize_command,
    parse_update,
    to_html,
)

TOKEN = "123456789:" + "A" * 35
CHAT = 555000111


class FakeTelegram:
    def __init__(self) -> None:
        self.updates: list[dict] = []
        self.sent: list[tuple[str, dict]] = []
        self.next_id = 1
        png = io.BytesIO()
        Image.new("RGB", (60, 30)).save(png, format="PNG")
        self.png = png.getvalue()

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/file/"):
            return httpx.Response(200, content=self.png)
        method = path.rsplit("/", 1)[1]
        if request.headers["content-type"].startswith("multipart"):
            self.sent.append((method, {"multipart": request.content}))
            return httpx.Response(200, json={"ok": True, "result": {}})
        data = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if method == "getUpdates":
            batch = [u for u in self.updates if u["update_id"] >= int(data["offset"])]
            return httpx.Response(200, json={"ok": True, "result": batch})
        if method == "getFile":
            return httpx.Response(200, json={"ok": True, "result": {"file_path": "p/1.jpg"}})
        self.sent.append((method, data))
        return httpx.Response(200, json={"ok": True, "result": {}})

    def message(self, **fields) -> None:
        msg = {"chat": {"id": CHAT, "type": "private"}, "from": {"first_name": "Secretname"}}
        self.updates.append({"update_id": self.next_id, "message": msg | fields})
        self.next_id += 1


@pytest.fixture
def tg(h: Harness):
    fake = FakeTelegram()
    api = TelegramApi(TOKEN, httpx.Client(transport=httpx.MockTransport(fake.handler)))
    h.bot.open_image = lambda ref: api.open_image(ref, 1_000_000)
    h.bot.sample_url = SAMPLE_REF

    def say(**fields) -> list[str]:
        before = len(fake.sent)
        fake.message(**fields)
        poller = Poller(api, h.bot, TelegramMessenger(api, h.photo), h.store)
        poller.offset = fake.next_id - 1
        poller.poll_once(timeout=0)
        poller.close()  # waits for the worker
        return [d.get("text", "") for _, d in fake.sent[before:]]

    return say, fake, h


def test_full_demo_flow_over_telegram(tg) -> None:
    say, fake, h = tg
    r = say(text="/start")
    assert "student prototype" in r[0] and "English" in r[1]
    say(text="1")
    assert "simulated farm" in say(text="/demo")[0]
    h.meter.queue.append(meter_reading("48312"))
    r = say(photo=[{"file_id": "small", "width": 90, "height": 60},
                   {"file_id": "big", "width": 1280, "height": 960}])
    assert r == ["I read <b>48,312 m³</b>. Correct? Reply YES or send a new photo."]
    assert fake.sent[-1][1]["parse_mode"] == "HTML"
    assert not h.meter.paths[-1].exists()
    say(text="YES")
    assert "<b>3 h 24 min</b>" in say(text="SIMULATE 41")[0]
    assert "<b>76%</b>" in say(text="EC 7.2")[0]

    farm = h.store.get_farm(phone_hash(f"telegram:{CHAT}", SALT))
    assert farm is not None
    dump = json.dumps([tuple(r) for t in ("farms", "messages", "events")
                       for r in h.store.query(f"SELECT * FROM {t}")], default=str)
    assert str(CHAT) not in dump and "Secretname" not in dump
    assert all(m["latency_ms"] is not None for m in h.store.messages(farm.id)
               if m["direction"] == "out")

    assert "deleted" in say(text="DELETE")[0]
    assert h.store.list_farms() == []


def test_sample_is_uploaded_as_a_photo(tg) -> None:
    say, fake, _ = tg
    say(text="hi")
    say(text="SAMPLE")
    assert fake.sent[-1][0] == "sendPhoto"


def test_updates_are_not_repeated(tg) -> None:
    say, fake, h = tg
    api = TelegramApi(TOKEN, httpx.Client(transport=httpx.MockTransport(fake.handler)))
    fake.message(text="hi")
    poller = Poller(api, h.bot, TelegramMessenger(api), h.store)
    assert poller.poll_once(timeout=0) == 1
    assert poller.poll_once(timeout=0) == 0
    poller.close()


def test_parse_update_kinds() -> None:
    def u(chat_type="private", **m):
        return {"update_id": 1, "message": {"chat": {"id": 7, "type": chat_type}} | m}

    assert parse_update(u(chat_type="group", text="hi")) is None
    assert parse_update({"update_id": 2, "edited_message": {}}) is None
    loc = parse_update(u(location={"latitude": 23.1, "longitude": 53.8}))
    assert loc.kind == "location" and loc.latitude == 23.1
    assert parse_update(u(voice={"file_id": "v", "mime_type": "audio/ogg"})).kind == "audio"
    assert parse_update(u(sticker={"file_id": "s"})).kind == "media"
    doc = parse_update(u(document={"file_id": "d", "mime_type": "image/png"}, caption="EC"))
    assert doc.kind == "image" and doc.text == "EC"
    assert parse_update(u(contact={"phone_number": "+999000000001"})).text == ""


def test_commands_and_bold() -> None:
    assert normalize_command("/start") == "hello"
    assert normalize_command("/status@SaqiBot") == "status"
    assert normalize_command("/simulate 41") == "simulate 41"
    assert normalize_command("EC 7.2") == "EC 7.2"
    assert to_html("a < b & *41 m³*") == "a &lt; b &amp; <b>41 m³</b>"
    assert phone_hash("telegram:999000000001", SALT) != phone_hash("+999000000001", SALT)


def test_token_never_appears_in_errors(caplog) -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}")

    api = TelegramApi(TOKEN, httpx.Client(transport=httpx.MockTransport(boom)))
    with caplog.at_level(logging.WARNING), pytest.raises(TelegramError) as e:
        api.call("getMe")
    assert TOKEN not in str(e.value) and e.value.__cause__ is None


def test_unit_choices_become_a_keyboard():
    sent = []

    class Api:
        def call(self, method, data=None, files=None):
            sent.append((method, data))

    TelegramMessenger(Api()).send("telegram:1", Reply("Which unit?", choices=["m³", "litres"]))
    markup = json.loads(sent[0][1]["reply_markup"])
    assert [k["text"] for k in markup["keyboard"][0]] == ["m³", "litres"]
