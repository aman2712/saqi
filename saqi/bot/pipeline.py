"""What every channel does with a message: handle it, send the replies, record the latency."""

from __future__ import annotations

import logging
import time

from saqi.bot.conversation import Bot, HandleResult, ImageOpener, Inbound, Reply
from saqi.bot.i18n import t
from saqi.bot.messenger import Messenger
from saqi.bot.settings import Settings
from saqi.bot.store import Store

log = logging.getLogger("saqi.bot.pipeline")


def handle_and_send(bot: Bot, messenger: Messenger, store: Store, inbound: Inbound,
                    delete_media: bool = False) -> None:
    """Blocking. Callers run it in a thread, one message at a time per sender."""
    try:
        result: HandleResult = bot.handle(inbound)
    except Exception:  # Bot.handle already catches; this is the last line of defence
        log.exception("handler crashed")
        result = HandleResult(None, "en", [Reply(t("en", "errors.generic"))])
    for reply in result.replies:
        try:
            messenger.send(inbound.phone, reply)
        except Exception as e:  # the class name only: messages may contain URLs with tokens
            log.error("sending a reply failed: %s", e.__class__.__name__)
            if result.farm_id is not None:
                store.add_event(result.farm_id, "error",
                                {"kind": "send", "error": e.__class__.__name__})
            continue
        latency_ms = int((time.time() - inbound.received_at) * 1000)
        if result.farm_id is not None and store.get_farm_by_id(result.farm_id):
            store.add_message(result.farm_id, "out", reply.text, "text", latency_ms)
    if delete_media:
        for url, _ in inbound.media:
            messenger.delete_media(url)


def build_bot(settings: Settings, store: Store, open_image: ImageOpener,
              sample_url: str | None = None) -> Bot:
    """The bot with the real reader, EC reader and language model."""
    import anthropic

    from saqi.bot.llm import ClaudeBotLLM
    from saqi.ec_reader import ClaudeEcReader
    from saqi.meter_reader import ClaudeMeterReader

    vision_client = anthropic.Anthropic(timeout=30.0, max_retries=1)
    llm = (ClaudeBotLLM(settings.bot_model, settings.bot_effort, settings.extract_timeout_s,
                        settings.phrase_timeout_s) if settings.llm_enabled else None)
    return Bot(store=store, salt=settings.phone_salt,
               meter_backend=ClaudeMeterReader(client=vision_client),
               ec_backend=ClaudeEcReader(client=vision_client), open_image=open_image, llm=llm,
               llm_replies=settings.llm_replies, sample_url=sample_url)


__all__ = ["build_bot", "handle_and_send"]
