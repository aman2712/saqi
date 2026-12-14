"""User-facing strings, loaded from saqi/bot/strings/{en,ar,hi}.yaml.

Keys are nested in the YAML and flattened with dots here ("fmt.duration_hm"). A key missing
from Arabic or Hindi falls back to English, and `missing_keys()` lists such gaps for the tests.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

import yaml

STRINGS_DIR = Path(__file__).parent / "strings"
LANGS = ("en", "ar", "hi")
RLM = "\u200f"  # RIGHT-TO-LEFT MARK


def _flatten(d: dict, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        else:
            out[key] = str(v).rstrip("\n")
    return out


@cache
def table(lang: str) -> dict[str, str]:
    with open(STRINGS_DIR / f"{lang}.yaml", encoding="utf-8") as f:
        return _flatten(yaml.safe_load(f) or {})


def t(lang: str, key: str) -> str:
    """The raw string for `key` in `lang` (English if missing). Placeholders are left as-is."""
    lang = lang if lang in LANGS else "en"
    value = table(lang).get(key)
    if value is None:
        value = table("en").get(key)
    if value is None:
        raise KeyError(f"no string {key!r}")
    return value


def missing_keys(lang: str) -> list[str]:
    return sorted(set(table("en")) - set(table(lang)))


def finalize(text: str, lang: str) -> str:
    """Last step before sending. Arabic: start every line with RLM so WhatsApp lays the
    paragraph out right-to-left even when a line begins with *bold* digits or an emoji."""
    if lang != "ar":
        return text
    return "\n".join(RLM + line if line.strip() else line for line in text.split("\n"))
