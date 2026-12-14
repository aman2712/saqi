"""Telegram adapter: the same bot, over long polling. No tunnel, no webhook, no message cap.

    uv run python -m saqi.bot.telegram            # run the bot
    uv run python -m saqi.bot.telegram --check    # is the token accepted? prints the bot's link

Needs TELEGRAM_BOT_TOKEN (from @BotFather), SAQI_PHONE_SALT and ANTHROPIC_API_KEY in .env.

Only private chats are answered. The Telegram user id is hashed like a phone number; names and
usernames are never read. Photos are downloaded, re-encoded without metadata, read and deleted
(Telegram keeps its own copy in the chat). The bot token is part of every API URL, so request
URLs are never logged.
"""

from __future__ import annotations

import argparse
import contextlib
import html
import json
import logging
import re
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from saqi.bot.app import ensure_sample
from saqi.bot.conversation import Bot, Inbound, Reply
from saqi.bot.media import MediaError, downloaded_image
from saqi.bot.messenger import Messenger
from saqi.bot.pipeline import build_bot, handle_and_send
from saqi.bot.settings import Settings
from saqi.bot.store import Store

log = logging.getLogger("saqi.bot.telegram")

API = "https://api.telegram.org"
SAMPLE_REF = "sample:meter"  # stands for the local sample photo, uploaded on demand
FILE_REF = "tg-file:"  # a photo still on Telegram, resolved to a URL only when it is read
POLL_SECONDS = 25


class TelegramError(RuntimeError):
    """A Bot API call failed. The message never contains the token."""


class TelegramApi:
    def __init__(self, token: str, client: httpx.Client | None = None) -> None:
        self._token = token
        self.http = client or httpx.Client(timeout=POLL_SECONDS + 15)

    def call(self, method: str, data: dict | None = None, files: dict | None = None):
        try:
            resp = self.http.post(f"{API}/bot{self._token}/{method}", data=data, files=files)
            body = resp.json()
        except (httpx.HTTPError, ValueError) as e:
            raise TelegramError(f"{method}: {e.__class__.__name__}") from None
        if not body.get("ok"):
            raise TelegramError(f"{method}: {body.get('error_code')} {body.get('description')}")
        return body["result"]

    @contextlib.contextmanager
    def open_image(self, ref: str, max_bytes: int) -> Iterator[Path]:
        """Like `downloaded_image`, for a "tg-file:<file_id>" reference."""
        try:
            info = self.call("getFile", {"file_id": ref.removeprefix(FILE_REF)})
        except TelegramError as e:
            raise MediaError(str(e)) from None
        url = f"{API}/file/bot{self._token}/{info['file_path']}"
        with downloaded_image(url, None, max_bytes, client=self.http) as path:
            yield path


def to_html(text: str) -> str:
    """WhatsApp-style *bold* to Telegram HTML. Everything else is escaped."""
    return re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", html.escape(text, quote=False))


class TelegramMessenger:
    def __init__(self, api: TelegramApi, sample_path: Path | None = None) -> None:
        self.api = api
        self.sample_path = sample_path

    def send(self, to: str, reply: Reply) -> None:
        chat_id = to.removeprefix("telegram:")
        if reply.media_url == SAMPLE_REF and self.sample_path is not None:
            self.api.call("sendPhoto", {"chat_id": chat_id, "caption": reply.text},
                          files={"photo": ("meter.png", self.sample_path.read_bytes(),
                                           "image/png")})
            return
        extra: dict = {}
        if reply.choices:  # a tap sends the button's label back as an ordinary message
            extra["reply_markup"] = json.dumps(  # form-encoded request: nested JSON as text
                {"keyboard": [[{"text": c} for c in reply.choices]],
                 "one_time_keyboard": True, "resize_keyboard": True}, ensure_ascii=False)
        try:
            self.api.call("sendMessage", {"chat_id": chat_id, "text": to_html(reply.text),
                                          "parse_mode": "HTML", **extra})
        except TelegramError as e:
            if ": 400 " not in str(e):
                raise
            self.api.call("sendMessage", {"chat_id": chat_id, "text": reply.text, **extra})

    def delete_media(self, url: str) -> None:
        return None  # a bot cannot delete a user's photo from their own chat


def normalize_command(text: str) -> str:
    """'/start' -> 'hello', '/status@SaqiBot' -> 'status', '/simulate 41' -> 'simulate 41'."""
    m = re.match(r"/([A-Za-z_]+)(?:@\w+)?(.*)$", text.strip(), re.S)
    if not m:
        return text
    name = "hello" if m.group(1).lower() == "start" else m.group(1)
    return (name + m.group(2)).strip()


def parse_update(update: dict, received_at: float | None = None) -> Inbound | None:
    """One Telegram update -> Inbound. None for anything that is not a private chat message."""
    msg = update.get("message")
    if not msg or (msg.get("chat") or {}).get("type") != "private":
        return None
    media: list[tuple[str, str]] = []
    document = msg.get("document") or {}
    if msg.get("photo"):
        largest = max(msg["photo"], key=lambda p: p.get("width", 0) * p.get("height", 0))
        media = [(FILE_REF + largest["file_id"], "image/jpeg")]
    elif document:  # a photo sent "as a file", or something else
        ctype = (document.get("mime_type") or "application/octet-stream").lower()
        media = [(FILE_REF + document["file_id"], ctype)]
    elif msg.get("voice") or msg.get("audio"):
        voice = msg.get("voice") or msg.get("audio")
        media = [(FILE_REF + voice["file_id"], voice.get("mime_type") or "audio/ogg")]
    elif msg.get("sticker") or msg.get("video") or msg.get("video_note") or msg.get("contact"):
        media = [("unsupported", "application/octet-stream")]  # a contact is never read
    location = msg.get("location") or {}
    return Inbound(
        phone=f"telegram:{msg['chat']['id']}",
        text=normalize_command(msg.get("text") or msg.get("caption") or ""),
        media=media,
        latitude=location.get("latitude"),
        longitude=location.get("longitude"),
        message_sid=f"tg{update.get('update_id')}",
        received_at=received_at or time.time(),
    )


class Poller:
    """getUpdates loop. Messages of one chat run in order; different chats run in parallel."""

    def __init__(self, api: TelegramApi, bot: Bot, messenger: Messenger, store: Store,
                 workers: int = 4) -> None:
        self.api, self.bot, self.messenger, self.store = api, bot, messenger, store
        self.pool = ThreadPoolExecutor(max_workers=workers)
        self.offset = 0
        self._queues: dict[str, list[Inbound]] = {}
        self._lock = threading.Lock()

    def poll_once(self, timeout: int = POLL_SECONDS) -> int:
        updates = self.api.call("getUpdates", {"offset": self.offset, "timeout": timeout,
                                               "allowed_updates": '["message"]'})
        for update in updates:
            self.offset = update["update_id"] + 1
            inbound = parse_update(update)
            if inbound is not None:
                self.submit(inbound)
        return len(updates)

    def submit(self, inbound: Inbound) -> None:
        with self._lock:
            queue = self._queues.get(inbound.phone)
            if queue is not None:  # a worker is already draining this chat
                queue.append(inbound)
                return
            self._queues[inbound.phone] = [inbound]
        self.pool.submit(self._drain, inbound.phone)

    def _drain(self, chat: str) -> None:
        while True:
            with self._lock:
                if not self._queues[chat]:
                    del self._queues[chat]
                    return
                inbound = self._queues[chat].pop(0)
            try:
                handle_and_send(self.bot, self.messenger, self.store, inbound)
            except Exception as e:  # keep serving this chat
                log.error("processing a message failed: %s", e.__class__.__name__)

    def run(self) -> None:
        while True:
            try:
                self.poll_once()
            except TelegramError as e:
                log.warning("polling failed (%s); retrying in 3 s", e)
                time.sleep(3)

    def close(self) -> None:
        self.pool.shutdown(wait=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m saqi.bot.telegram")
    p.add_argument("--check", action="store_true", help="verify the token and exit")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx logs every request URL at INFO, and Telegram URLs contain the bot token
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)

    settings = Settings.from_env()
    problems = settings.telegram_problems()
    if problems:
        for line in problems:
            print(f"  ✗ {line}", file=sys.stderr)
        return 1
    api = TelegramApi(settings.telegram_bot_token)
    try:
        me = api.call("getMe")
        hook = api.call("getWebhookInfo")
    except TelegramError as e:
        print(f"  ✗ Telegram rejected the token or is unreachable: {e}", file=sys.stderr)
        return 1
    link = f"https://t.me/{me['username']}"
    print(f"  ✓ Telegram bot @{me['username']} is ready. Testers open: {link}")
    if args.check:
        return 0
    if hook.get("url"):
        print("  ✗ This bot has a webhook set, so polling would fail. Use a new bot.",
              file=sys.stderr)
        return 1

    store = Store(settings.db_path)
    sample = ensure_sample()
    bot = build_bot(settings, store,
                    open_image=lambda ref: api.open_image(ref, settings.max_media_bytes),
                    sample_url=SAMPLE_REF if sample else None)
    poller = Poller(api, bot, TelegramMessenger(api, sample), store)
    print("  Listening. Keep this running while testers use the bot. Ctrl-C to stop.")
    try:
        poller.run()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        poller.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
