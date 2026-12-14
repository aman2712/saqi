"""Sending replies: Twilio's REST Messages API, or an in-memory log for local rehearsal."""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Protocol

from saqi.bot.conversation import Reply

log = logging.getLogger("saqi.bot.messenger")

_MEDIA_URL = re.compile(r"/Messages/(MM[0-9a-fA-F]{32})/Media/(ME[0-9a-fA-F]{32})")


class Messenger(Protocol):
    def send(self, to: str, reply: Reply) -> None: ...

    def delete_media(self, url: str) -> None: ...


def as_whatsapp(number: str) -> str:
    return number if number.startswith("whatsapp:") else f"whatsapp:{number}"


class TwilioMessenger:
    def __init__(self, account_sid: str, auth_token: str, from_: str) -> None:
        from twilio.http.http_client import TwilioHttpClient
        from twilio.rest import Client

        self.from_ = as_whatsapp(from_)
        self.client = Client(account_sid, auth_token, http_client=TwilioHttpClient(timeout=15))

    def send(self, to: str, reply: Reply) -> None:
        kwargs: dict = {"from_": self.from_, "to": as_whatsapp(to), "body": reply.text}
        if reply.media_url:
            kwargs["media_url"] = [reply.media_url]
        msg = self.client.messages.create(**kwargs)
        log.info("sent %s (%d chars)", msg.sid, len(reply.text))

    def delete_media(self, url: str) -> None:
        """Best effort: remove the inbound photo from Twilio's storage too."""
        m = _MEDIA_URL.search(url)
        if not m:
            return
        try:
            self.client.messages(m.group(1)).media(m.group(2)).delete()
        except Exception as e:  # never fail a reply because of this
            log.warning("could not delete Twilio media: %s", e.__class__.__name__)


class LogMessenger:
    """SAQI_SEND_MODE=log: replies are kept in memory and served at /dev/outbox."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.sent: list[dict] = []

    def send(self, to: str, reply: Reply) -> None:
        with self._lock:
            self.sent.append({"seq": len(self.sent), "to": to, "text": reply.text,
                              "media_url": reply.media_url, "ts": time.time()})
        log.info("[log mode] reply: %s", reply.text.replace("\n", " | "))

    def since(self, seq: int, to: str | None = None) -> list[dict]:
        with self._lock:
            return [m for m in self.sent[seq:] if to is None or m["to"] == to]

    def delete_media(self, url: str) -> None:
        return None
