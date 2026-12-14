"""Fakes for the WhatsApp bot tests: no network, no Twilio, no language model."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from saqi.bot.conversation import Bot, Inbound
from saqi.bot.llm import Extraction
from saqi.bot.store import Store
from saqi.ec_reader import EcReading
from saqi.et0 import ET0Day, ET0Error, ET0Forecast
from saqi.meter_reader import MeterReading, ReaderCall

SALT = "test-salt-0123456789abcdef"
PHONE = "whatsapp:+999000000001"
ET0_TODAY = 3.42  # the README's Mezaira'a value on 7 Dec 2026


def meter_reading(raw: str | None, confidence: float = 0.95, issues: list[str] | None = None,
                  needs_retake: bool = False, unit: str | None = "m³") -> MeterReading:
    value = float(raw) if raw is not None else None
    return MeterReading(value=value, raw_digits=raw, confidence=confidence, issues=issues or [],
                        needs_retake=needs_retake or raw is None,
                        retake_reason="unreadable" if raw is None else None, unit=unit)


class FakeMeterBackend:
    """Returns queued readings in order; checks it was given a real, metadata-free file."""

    def __init__(self) -> None:
        self.queue: list[MeterReading | Exception] = []
        self.paths: list[Path] = []

    def read(self, image_path: str | Path) -> ReaderCall:
        p = Path(image_path)
        assert p.exists(), "the reader must get the photo before it is deleted"
        self.paths.append(p)
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return ReaderCall(reading=item, model="fake")


class FakeEcBackend:
    def __init__(self) -> None:
        self.queue: list[EcReading | Exception] = []

    def read(self, image_path: str | Path) -> EcReading:
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeLLM:
    """extract(): a dict text -> Extraction. phrase(): a dict kind -> text (or None)."""

    def __init__(self) -> None:
        self.extractions: dict[str, Extraction] = {}
        self.phrases: dict[str, str | None] = {}
        self.phrase_calls: list[dict] = []
        self.extract_calls: list[str] = []

    def extract(self, text: str, stage: str, lang: str) -> Extraction | None:
        self.extract_calls.append(text)
        return self.extractions.get(text)

    def phrase(self, kind: str, lang: str, reference: str, placeholders: dict[str, str],
               must_include: list[str]) -> str | None:
        self.phrase_calls.append({"kind": kind, "lang": lang, "reference": reference,
                                  "must_include": must_include})
        return self.phrases.get(kind)


def extraction(**kw) -> Extraction:
    base = {"intent": "other", "number": None, "unit": "none", "crop": "none",
            "irrigation": "none", "location": "none", "language": "none"}
    return Extraction(**(base | kw))


class FakeEt0:
    def __init__(self, value: float = ET0_TODAY) -> None:
        self.value = value
        self.fail = False
        self.calls = 0

    def __call__(self, lat: float | None = None, lon: float | None = None) -> ET0Forecast:
        self.calls += 1
        if self.fail:
            raise ET0Error("offline (test)")
        today = date(2026, 12, 14)
        return ET0Forecast(latitude=lat or 0, longitude=lon or 0, today=today,
                           today_et0_mm=self.value, days=[ET0Day(day=today, et0_mm=self.value)],
                           source="fake Open-Meteo")


@contextlib.contextmanager
def local_image(url: str) -> Iterator[Path]:
    """open_image for unit tests: the 'URL' is a local path."""
    yield Path(url)


class Clock:
    def __init__(self, start: float = 1_800_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def store(tmp_path: Path) -> Iterator[Store]:
    s = Store(tmp_path / "bot.sqlite3")
    yield s
    s.close()


@pytest.fixture
def photo(tmp_path: Path) -> Path:
    from PIL import Image

    p = tmp_path / "meter.png"
    Image.new("RGB", (64, 32), (200, 200, 200)).save(p)
    return p


class Harness:
    def __init__(self, store: Store, photo: Path) -> None:
        self.store = store
        self.photo = photo
        self.meter = FakeMeterBackend()
        self.ec = FakeEcBackend()
        self.llm = FakeLLM()
        self.et0 = FakeEt0()
        self.clock = Clock()
        self.bot = Bot(store=store, salt=SALT, meter_backend=self.meter, ec_backend=self.ec,
                       open_image=local_image, llm=self.llm, sample_url="https://x/s.png",
                       et0_fetch=self.et0, clock=self.clock)

    def send(self, text: str = "", image: bool = False, phone: str = PHONE, **kw) -> list[str]:
        media = [(str(self.photo), "image/jpeg")] if image else []
        res = self.bot.handle(Inbound(phone=phone, text=text, media=media, **kw))
        return [r.text for r in res.replies]

    def farm(self, phone: str = PHONE):
        from saqi.bot.store import phone_hash

        return self.store.get_farm(phone_hash(phone, SALT))

    def events(self, type_: str) -> list:
        return self.store.events(type_=type_)


@pytest.fixture
def h(store: Store, photo: Path) -> Harness:
    return Harness(store, photo)


@pytest.fixture
def ready_demo(h: Harness) -> Harness:
    """English demo farm with a confirmed first reading of 48,312 m³ (5 whole wheels)."""
    h.send("hello")
    h.send("1")
    h.send("DEMO")
    h.meter.queue.append(meter_reading("48312"))
    h.send(image=True)
    h.send("YES")
    assert h.farm().stage == "ready"
    return h
