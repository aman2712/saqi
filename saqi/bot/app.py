"""FastAPI app: the Twilio WhatsApp webhook.

    uv run uvicorn saqi.bot.app:app --port 8000        (scripts/run_bot.sh does this for you)

POST /twilio/whatsapp
  1. Validate Twilio's X-Twilio-Signature (HMAC-SHA1 of the public URL + form fields).
  2. Answer at once with an empty TwiML 200 response, so Twilio's ~15 s timeout never fires.
  3. Handle the message in a background task (one at a time per sender, in arrival order) and
     send each reply through Twilio's REST Messages API.
GET /health                 liveness
GET /samples/meter.png      the synthetic sample meter photo sent by the SAMPLE command
GET /dev/outbox             replies, only when SAQI_SEND_MODE=log (local rehearsal)
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter, OrderedDict, defaultdict
from functools import partial
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse

from saqi.bot.conversation import Bot, Inbound
from saqi.bot.media import downloaded_image
from saqi.bot.messenger import LogMessenger, Messenger, TwilioMessenger
from saqi.bot.pipeline import build_bot, handle_and_send
from saqi.bot.settings import Settings
from saqi.bot.store import Store

log = logging.getLogger("saqi.bot.app")

EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'
SAMPLE_PATH = Path(".cache/saqi/samples/meter.png")
# Synthetic farm meter (eval/synthetic/generate.py) used for SAMPLE: light dust, 6 wheels.
SAMPLE_SEED, SAMPLE_INDEX = 42, 0


def ensure_sample(path: Path = SAMPLE_PATH) -> Path | None:
    if path.exists():
        return path
    try:
        from eval.synthetic.generate import make_sample

        sample = make_sample(SAMPLE_SEED, SAMPLE_INDEX, "farm_bulk")
        path.parent.mkdir(parents=True, exist_ok=True)
        sample.image.save(path)
        return path
    except Exception as e:  # the SAMPLE command then says it is unavailable
        log.warning("could not create the sample photo: %s", e)
        return None


def parse_inbound(params: dict[str, str]) -> Inbound:
    media = []
    try:
        n = int(params.get("NumMedia", "0") or 0)
    except ValueError:
        n = 0
    for i in range(min(n, 10)):
        url = params.get(f"MediaUrl{i}")
        if url:
            media.append((url, (params.get(f"MediaContentType{i}") or "").lower()))

    def _f(key: str) -> float | None:
        try:
            return float(params[key]) if params.get(key) not in (None, "") else None
        except ValueError:
            return None

    return Inbound(
        phone=params.get("From", ""),
        text=params.get("Body", "") or "",
        media=media,
        latitude=_f("Latitude"),
        longitude=_f("Longitude"),
        message_sid=params.get("MessageSid", "") or params.get("SmsMessageSid", ""),
        received_at=time.time(),
    )


def signed_url(request: Request, public_base_url: str | None) -> str:
    """The URL Twilio signed: the public tunnel URL, not the local one uvicorn sees."""
    path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if public_base_url:
        return public_base_url + path
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    return f"{proto}://{host}{path}"


class Dispatcher:
    """Runs messages in the background: per-sender order, dedupe of Twilio retries."""

    def __init__(self, bot: Bot, messenger: Messenger, store: Store,
                 delete_media: bool = False) -> None:
        self.bot = bot
        self.messenger = messenger
        self.store = store
        self.delete_media = delete_media
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._seen: OrderedDict[str, None] = OrderedDict()
        self.inflight: Counter[str] = Counter()

    def accept(self, inbound: Inbound) -> bool:
        sid = inbound.message_sid
        if sid:
            if sid in self._seen:
                return False
            self._seen[sid] = None
            while len(self._seen) > 5000:
                self._seen.popitem(last=False)
        self.inflight[inbound.phone] += 1
        return True

    async def process(self, inbound: Inbound) -> None:
        try:
            async with self._locks[inbound.phone]:
                await self._process(inbound)
        finally:
            self.inflight[inbound.phone] -= 1
            if self.inflight[inbound.phone] <= 0:
                del self.inflight[inbound.phone]

    async def _process(self, inbound: Inbound) -> None:
        await asyncio.to_thread(handle_and_send, self.bot, self.messenger, self.store, inbound,
                                self.delete_media)


def create_app(settings: Settings | None = None, bot: Bot | None = None,
               messenger: Messenger | None = None, store: Store | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    problems = settings.problems()
    if problems and bot is None:
        raise RuntimeError("Bot configuration problems:\n  - " + "\n  - ".join(problems)
                           + "\nRun: uv run python -m saqi.bot.settings --check")
    store = store or Store(settings.db_path)
    if messenger is None:
        messenger = (LogMessenger() if settings.send_mode == "log" else
                     TwilioMessenger(settings.twilio_account_sid, settings.twilio_auth_token,
                                     settings.twilio_whatsapp_from))
    sample = ensure_sample()
    if bot is None:
        auth = ((settings.twilio_account_sid, settings.twilio_auth_token)
                if settings.twilio_account_sid else None)
        bot = build_bot(
            settings, store,
            open_image=partial(downloaded_image, auth=auth, max_bytes=settings.max_media_bytes),
            sample_url=(f"{settings.public_base_url}/samples/meter.png"
                        if settings.public_base_url and sample else None),
        )
    dispatcher = Dispatcher(bot, messenger, store,
                            delete_media=settings.delete_twilio_media
                            and settings.send_mode == "twilio")

    app = FastAPI(title="Saqi WhatsApp bot", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.dispatcher = dispatcher
    app.state.store = store
    app.state.messenger = messenger

    validator = None
    if settings.validate_signature:
        from twilio.request_validator import RequestValidator

        validator = RequestValidator(settings.twilio_auth_token)

    @app.post("/twilio/whatsapp")
    async def whatsapp(request: Request, background: BackgroundTasks) -> Response:
        form = await request.form()
        params = {k: str(v) for k, v in form.multi_items()}
        if validator is not None:
            signature = request.headers.get("x-twilio-signature", "")
            url = signed_url(request, settings.public_base_url)
            if not signature or not validator.validate(url, params, signature):
                log.warning("rejected a request with a bad Twilio signature (url=%s)", url)
                raise HTTPException(status_code=403, detail="invalid signature")
        inbound = parse_inbound(params)
        if not inbound.phone:
            raise HTTPException(status_code=400, detail="missing From")
        if dispatcher.accept(inbound):
            background.add_task(dispatcher.process, inbound)
        return Response(content=EMPTY_TWIML, media_type="application/xml")

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}

    @app.get("/samples/meter.png")
    async def sample_photo() -> Response:
        if sample is None or not sample.exists():
            raise HTTPException(status_code=404)
        return FileResponse(sample, media_type="image/png")

    if isinstance(messenger, LogMessenger):
        log_messenger = messenger

        @app.get("/dev/outbox")
        async def outbox(phone: str, since: int = 0) -> JSONResponse:
            busy = dispatcher.inflight.get(phone, 0) > 0
            return JSONResponse({"replies": log_messenger.since(since, phone), "busy": busy,
                                 "next": len(log_messenger.sent)})

    return app


def _lazy_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return create_app()


def __getattr__(name: str):  # `uvicorn saqi.bot.app:app` builds the app on first access
    if name == "app":
        global app
        app = _lazy_app()
        return app
    raise AttributeError(name)


__all__ = ["create_app"]
