"""Web channel: the same bot, for the chat pane on the website (site/live.html).

POST /chat     form fields: text, state, and optionally a photo. Returns the replies.
GET  /health   liveness

Nothing is stored on the server, so it runs on serverless hosting without a database. The
conversation state (language, farm profile, last reading) goes back to the browser as a signed
token, and the browser returns it with the next message. The signature stops anyone editing it;
the contents are the visitor's own answers. Each request loads the token into an in-memory store,
runs the ordinary bot and throws the store away.

A public page that calls a paid API needs limits: photo and text size, allowed origins, and a
request limit per address and per server process. The process limit is only a first barrier,
because a serverless host runs several processes. The hard limits are the host's firewall rule
and the spend cap on the API key (docs/web_chat.md).
"""

from __future__ import annotations

import base64
import contextlib
import copy
import hashlib
import hmac
import io
import json
import logging
import os
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image

from saqi.bot.conversation import Bot, Inbound
from saqi.bot.media import MediaError, temporary_png
from saqi.bot.pipeline import build_bot
from saqi.bot.settings import Settings
from saqi.bot.store import Farm, Store, phone_hash

log = logging.getLogger("saqi.bot.web")

DEFAULT_ORIGINS = "https://aman2712.github.io"
SENDER = "web:visitor"  # every request has its own store, so one name is enough
SAMPLE_REF = "sample:meter"  # the page shows its own copy of the sample photo
MAX_TEXT = 500
MAX_STATE = 8_000
MAX_PHOTO_BYTES = 4_000_000  # Vercel refuses request bodies over 4.5 MB
MAX_PHOTO_PIXELS = 25_000_000
STATE_MAX_AGE_S = 30 * 24 * 3600


class StateError(ValueError):
    """The state token is damaged, expired or was not signed by this server."""


def _state_key(salt: str) -> bytes:
    return hmac.new(salt.encode(), b"saqi-web-state-v1", hashlib.sha256).digest()


def pack_state(state: dict, salt: str, now: float) -> str:
    body = json.dumps(state | {"iat": int(now)}, ensure_ascii=False, separators=(",", ":"))
    data = base64.urlsafe_b64encode(body.encode()).decode()
    return f"{data}.{hmac.new(_state_key(salt), data.encode(), hashlib.sha256).hexdigest()}"


def unpack_state(token: str, salt: str, now: float) -> dict:
    data, _, signature = token.rpartition(".")
    want = hmac.new(_state_key(salt), data.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want.encode(), signature.encode()):
        raise StateError("bad signature")
    state = json.loads(base64.urlsafe_b64decode(data))
    if now - state["iat"] > STATE_MAX_AGE_S:
        raise StateError("expired")
    return state


@dataclass
class RateLimiter:
    """Sliding windows in memory: per address, and for this whole server process."""

    per_minute: int = 15
    per_day: int = 120
    total_per_day: int = 1500
    clock: Callable[[], float] = time.time
    _hits: OrderedDict[str, deque[float]] = field(default_factory=OrderedDict)
    _all: deque[float] = field(default_factory=deque)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def allow(self, address: str) -> bool:
        now = self.clock()
        with self._lock:
            hits = self._hits.setdefault(address, deque())
            self._hits.move_to_end(address)
            while len(self._hits) > 10_000:
                self._hits.popitem(last=False)
            for window in (hits, self._all):
                while window and now - window[0] >= 86_400:
                    window.popleft()
            last_minute = sum(1 for h in hits if now - h < 60)
            if (last_minute >= self.per_minute or len(hits) >= self.per_day
                    or len(self._all) >= self.total_per_day):
                return False
            hits.append(now)
            self._all.append(now)
            return True


def client_address(request: Request) -> str:
    """Vercel overwrites X-Forwarded-For with the visitor's address, so it can be trusted there."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


def check_photo(data: bytes) -> None:
    """Refuse oversized or non-image uploads from the header, before decoding any pixels."""
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="photo_too_large")
    try:
        with Image.open(io.BytesIO(data)) as im:
            width, height = im.size
    except Exception:
        raise HTTPException(status_code=415, detail="not_a_photo") from None
    if width * height > MAX_PHOTO_PIXELS:
        raise HTTPException(status_code=413, detail="photo_too_large")


def allowed_origins() -> list[str]:
    raw = os.environ.get("SAQI_WEB_ORIGINS") or DEFAULT_ORIGINS
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


def _no_image(url: str) -> contextlib.AbstractContextManager[Path]:
    raise MediaError("no photo in this request")


def _expects(farm: Farm | None) -> str | None:
    """What the bot is waiting for, so the page can offer the right button."""
    if farm is None:
        return None
    pending = farm.meter.get("pending")
    if pending and pending["kind"] != "meter_unit":  # a reading waiting for YES
        return "yes"
    return farm.meter.get("expect")


def _instruments(store: Store, farm: Farm | None) -> dict:
    """The numbers behind this message's replies, for the gauges beside the chat."""
    if farm is None:
        return {"reading": None, "advice": None}
    out: dict = {"reading": None, "advice": None}
    meters = [r for r in store.readings(farm.id) if r["type"] == "meter"]
    if meters and meters[-1]["raw"]:
        out["reading"] = {"digits": meters[-1]["raw"], "unit": meters[-1]["unit"] or "m3"}
    analyses = store.events(farm.id, "analysis")
    if analyses:
        detail = json.loads(analyses[-1]["detail"])
        if detail.get("need_m3") is not None:
            out["advice"] = {k: detail.get(k) for k in
                             ("need_m3", "pumped_m3", "run_time_hours", "simulated")}
    return out


def _run(template: Bot, salt: str, state: dict | None, inbound: Inbound,
         photo: bytes | None) -> dict:
    """One message through the ordinary bot, with a store that lives only for this call."""
    store = Store(":memory:")
    try:
        sender = phone_hash(SENDER, salt)
        if state is not None:
            farm = store.create_farm(sender, state["language"], state["stage"])
            farm.profile, farm.meter = state["profile"], state["meter"]
            store.save_farm(farm)

        @contextlib.contextmanager
        def open_photo(_url: str) -> Iterator[Path]:
            with temporary_png(photo or b"") as path:
                yield path

        bot = copy.copy(template)  # shares the API clients; only the store and photo differ
        bot.store, bot.open_image = store, open_photo
        result = bot.handle(inbound)
        farm = store.get_farm(sender)
        instruments = _instruments(store, farm)
    finally:
        store.close()
    return {
        "lang": result.lang,
        "replies": [{"text": r.text, "choices": r.choices or [],
                     "sample": r.media_url == SAMPLE_REF} for r in result.replies],
        "stage": farm.stage if farm else None,
        "expects": _expects(farm),
        **instruments,
        "state": None if farm is None else {
            "language": farm.language, "stage": farm.stage,
            "profile": farm.profile, "meter": farm.meter},
    }


def create_web_app(settings: Settings | None = None, bot: Bot | None = None,
                   limiter: RateLimiter | None = None,
                   origins: list[str] | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    problems = settings.salt_problems()
    if problems:
        raise RuntimeError("Web chat configuration problems:\n  - " + "\n  - ".join(problems))
    template = bot or build_bot(settings, Store(":memory:"), open_image=_no_image,
                                sample_url=SAMPLE_REF)
    limits = limiter or RateLimiter()
    allowed = allowed_origins() if origins is None else origins
    salt = settings.phone_salt

    app = FastAPI(title="Saqi web chat", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=allowed, allow_methods=["GET", "POST"])

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/chat")
    def chat(request: Request, text: str = Form(""), state: str = Form(""),
             photo: UploadFile | None = File(None)) -> dict:  # noqa: B008 - FastAPI's syntax
        # CORS only hides the answer from other sites; this stops their requests being run.
        if request.headers.get("origin", "") not in allowed:
            raise HTTPException(status_code=403, detail="origin")
        if len(text) > MAX_TEXT or len(state) > MAX_STATE:
            raise HTTPException(status_code=413, detail="text_too_long")
        if not limits.allow(client_address(request)):
            raise HTTPException(status_code=429, detail="rate_limit")
        now = time.time()
        try:
            previous = unpack_state(state, salt, now) if state else None
        except StateError:
            raise HTTPException(status_code=409, detail="state") from None
        data = None
        if photo is not None:
            data = photo.file.read(MAX_PHOTO_BYTES + 1)
            check_photo(data)
        if not text.strip() and data is None:
            raise HTTPException(status_code=400, detail="empty")
        inbound = Inbound(phone=SENDER, text=text, received_at=now,
                          media=[("upload", "image/jpeg")] if data is not None else [])
        out = _run(template, salt, previous, inbound, data)
        if out["state"] is not None:
            out["state"] = pack_state(out["state"], salt, now)
        return out

    return app


__all__ = ["create_web_app"]
