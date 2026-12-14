"""Bot settings, read from the environment (.env). No secret has a default.

    uv run python -m saqi.bot.settings --check     # preflight: what is missing or unreachable
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from saqi.env import load_dotenv


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_whatsapp_from: str
    phone_salt: str
    public_base_url: str | None
    validate_signature: bool
    send_mode: str  # "twilio" | "log"
    db_path: Path
    bot_model: str
    bot_effort: str
    llm_enabled: bool
    llm_replies: bool
    phrase_timeout_s: float
    extract_timeout_s: float
    delete_twilio_media: bool
    max_media_bytes: int
    telegram_bot_token: str = ""

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv()
        e = os.environ.get
        return cls(
            twilio_account_sid=e("TWILIO_ACCOUNT_SID", "").strip(),
            twilio_auth_token=e("TWILIO_AUTH_TOKEN", "").strip(),
            twilio_whatsapp_from=e("TWILIO_WHATSAPP_FROM", "").strip(),
            phone_salt=e("SAQI_PHONE_SALT", "").strip(),
            public_base_url=(e("PUBLIC_BASE_URL") or "").strip().rstrip("/") or None,
            validate_signature=_bool("SAQI_VALIDATE_SIGNATURE", True),
            send_mode=(e("SAQI_SEND_MODE") or "twilio").strip().lower(),
            db_path=Path(e("SAQI_BOT_DB") or ".cache/saqi/bot.sqlite3"),
            bot_model=(e("SAQI_BOT_MODEL") or "claude-opus-5-5").strip(),
            bot_effort=(e("SAQI_BOT_EFFORT") or "low").strip(),
            llm_enabled=_bool("SAQI_BOT_LLM", True),
            llm_replies=_bool("SAQI_BOT_LLM_REPLIES", True),
            phrase_timeout_s=float(e("SAQI_PHRASE_TIMEOUT_S") or 6.0),
            extract_timeout_s=float(e("SAQI_EXTRACT_TIMEOUT_S") or 8.0),
            delete_twilio_media=_bool("SAQI_DELETE_TWILIO_MEDIA", True),
            max_media_bytes=int(e("SAQI_MAX_MEDIA_BYTES") or 10 * 1024 * 1024),
            telegram_bot_token=e("TELEGRAM_BOT_TOKEN", "").strip(),
        )

    def salt_problems(self) -> list[str]:
        if len(self.phone_salt) >= 16:
            return []
        return [
            "SAQI_PHONE_SALT must be set to a random string of at least 16 characters "
            "(e.g. `python -c \"import secrets; print(secrets.token_hex(32))\"`)."
        ]

    def telegram_problems(self) -> list[str]:
        out = self.salt_problems()
        if not re.fullmatch(r"\d+:[\w-]{30,}", self.telegram_bot_token):
            out.append("TELEGRAM_BOT_TOKEN is not set or does not look like a @BotFather token.")
        return out

    def problems(self) -> list[str]:
        """Configuration errors that stop the WhatsApp (Twilio) bot from working."""
        out: list[str] = self.salt_problems()
        if self.send_mode not in {"twilio", "log"}:
            out.append("SAQI_SEND_MODE must be 'twilio' or 'log'.")
        if self.send_mode == "twilio":
            for name, value in (
                ("TWILIO_ACCOUNT_SID", self.twilio_account_sid),
                ("TWILIO_AUTH_TOKEN", self.twilio_auth_token),
                ("TWILIO_WHATSAPP_FROM", self.twilio_whatsapp_from),
            ):
                if not value:
                    out.append(f"{name} is not set.")
            if self.twilio_whatsapp_from and not self.twilio_whatsapp_from.startswith(
                "whatsapp:"
            ):
                out.append("TWILIO_WHATSAPP_FROM must look like whatsapp:+14155238886.")
        if self.validate_signature and not self.twilio_auth_token:
            out.append("SAQI_VALIDATE_SIGNATURE is on but TWILIO_AUTH_TOKEN is not set.")
        return out


def _check() -> int:
    s = Settings.from_env()
    ok = True
    for p in s.problems():
        print(f"  ✗ {p}")
        ok = False
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    print(f"  {'✓' if has_key else '✗'} Anthropic credentials "
          f"{'found' if has_key else 'missing (ANTHROPIC_API_KEY): photos cannot be read'}")
    ok = ok and has_key
    print(f"  · send mode: {s.send_mode}; signature check: {s.validate_signature}; "
          f"model: {s.bot_model} ({s.bot_effort}); LLM replies: {s.llm_replies}")
    print(f"  · database: {s.db_path}")
    print(f"  · public URL: {s.public_base_url or '(not set: reconstructed from request headers)'}")
    try:
        from saqi.et0 import fetch_et0

        fc = fetch_et0()
        print(f"  ✓ Open-Meteo ET0 today at Mezaira'a: {fc.today_et0_mm:.2f} mm")
    except Exception as e:  # noqa: BLE001 - a preflight reports, it does not crash
        print(f"  ! Open-Meteo not reachable now ({e.__class__.__name__}); the bot will apologise")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m saqi.bot.settings")
    p.add_argument("--check", action="store_true", help="preflight check of the configuration")
    args = p.parse_args(argv)
    if args.check:
        return _check()
    p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
