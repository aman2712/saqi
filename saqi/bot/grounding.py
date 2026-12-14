"""Number-grounding guard: no number reaches a farmer unless the engine or the reader produced it.

How a reply with numbers is built
1. Code turns the engine / reader output into `Facts`: named values with a display precision
   and a unit (`Fact`), a pump time (`DurationFact`), or a short text with no digits
   (crop name, "simulated day" label).
2. The reply generator (language model, or the YAML template as fallback) writes text with a
   `{placeholder}` for every number. It never writes digits itself.
3. `fill()` replaces each placeholder with the formatted value, in bold.
4. `check()` pulls every number out of the finished text (ASCII, Arabic-Indic or Devanagari
   digits, thousands separators, decimal comma) and confirms that each one equals a fact,
   allowing for rounding to the precision shown. "51" passes for a need of 51.04; "52" does not.
5. `ground_reply()` falls back to the template if the model's text fails any check
   (unknown placeholder, missing required placeholder, a number not in the facts, too long),
   and logs every failure.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from saqi.bot.i18n import t
from saqi.bot.text import normalize_digits

log = logging.getLogger("saqi.bot.grounding")

MAX_LINES = 5
MAX_CHARS = 700


@dataclass(frozen=True)
class Fact:
    """A number from the engine or the reader, and how to show it."""

    value: float
    decimals: int = 0
    unit: str | None = None  # key under `unit.` in the strings files, e.g. "m3", "pct"
    bold: bool = True

    def shown(self) -> float:
        return round(self.value, self.decimals)


@dataclass(frozen=True)
class DurationFact:
    """A pump run time. Shown as hours and minutes, e.g. '3 h 24 min'."""

    hours: float
    bold: bool = True

    @property
    def parts(self) -> tuple[int, int]:
        total = round(self.hours * 60)
        return total // 60, total % 60


FactValue = Fact | DurationFact | str
Facts = Mapping[str, FactValue]

PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
# Any run of digits, with optional grouping/decimal separators between digit runs.
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


class GroundingError(ValueError):
    pass


def format_number(value: float, decimals: int) -> str:
    return f"{value:,.{decimals}f}"


def render(fact: FactValue, lang: str) -> str:
    if isinstance(fact, str):
        if re.search(r"\d", normalize_digits(fact)):
            raise GroundingError(f"text fact contains a digit: {fact!r}")
        return fact
    if isinstance(fact, DurationFact):
        h, m = fact.parts
        key = "fmt.duration_hm" if h and m else ("fmt.duration_h" if h else "fmt.duration_m")
        text = (t(lang, key).replace("{hours}", t(lang, f"plural.hour.{plural_class(h)}"))
                .replace("{minutes}", t(lang, f"plural.minute.{plural_class(m)}"))
                .replace("{h}", str(h)).replace("{m}", str(m)))
    else:
        text = format_number(fact.value, fact.decimals)
        if fact.unit:
            unit = t(lang, f"unit.{fact.unit}")
            text = f"{text}{unit}" if fact.unit == "pct" else f"{text} {unit}"
    return f"*{text}*" if fact.bold else text


def plural_class(n: int) -> str:
    """one (1), two (2), few (3-10), many (0, 11+): the classes Arabic needs; the strings
    files give the word for each class in every language."""
    if n == 1:
        return "one"
    if n == 2:
        return "two"
    return "few" if 3 <= n <= 10 else "many"


def placeholders(template: str) -> list[str]:
    return PLACEHOLDER.findall(template)


def fill(template: str, facts: Facts, lang: str) -> str:
    """Replace every {placeholder}. Unknown names raise GroundingError."""
    unknown = [p for p in placeholders(template) if p not in facts]
    if unknown:
        raise GroundingError(f"unknown placeholder(s): {', '.join(sorted(set(unknown)))}")
    return PLACEHOLDER.sub(lambda m: render(facts[m.group(1)], lang), template)


def allowed_numbers(facts: Facts) -> list[float]:
    out: list[float] = []
    for f in facts.values():
        if isinstance(f, Fact):
            out.append(f.shown())
            out.append(f.value)
        elif isinstance(f, DurationFact):
            h, m = f.parts
            out.extend([float(h), float(m)])
    return out


@dataclass(frozen=True)
class FoundNumber:
    token: str
    value: float
    decimals: int


def extract_numbers(text: str) -> list[FoundNumber]:
    """Every number in the text. '48,312' -> 48312; '7,2' -> 7.2; '٤١' -> 41; 'm3' -> 3."""
    found: list[FoundNumber] = []
    for m in _NUMBER.finditer(normalize_digits(text)):
        token = m.group(0)
        parts = re.split(r"([.,])", token)
        digits = parts[0::2]
        seps = parts[1::2]
        integer, decimal = digits[0], ""
        for sep, d in zip(seps, digits[1:], strict=True):
            if sep == "," and len(d) == 3 and not decimal:
                integer += d  # thousands grouping
            elif not decimal:
                decimal = d  # first decimal separator
            else:
                # "1.2.3": not a number format we produce; treat each part as a number
                found.append(FoundNumber(d, float(d), 0))
        value = float(integer + ("." + decimal if decimal else ""))
        found.append(FoundNumber(token, value, len(decimal)))
    return found


def _matches(n: FoundNumber, allowed: list[float]) -> bool:
    tol = 0.5 * 10 ** (-n.decimals) + 1e-9
    return any(abs(n.value - a) <= tol for a in allowed)


def check(text: str, facts: Facts) -> list[str]:
    """Problems with the outgoing text. Empty list = every number is grounded."""
    allowed = allowed_numbers(facts)
    return [
        f"ungrounded number {n.token!r}" for n in extract_numbers(text) if not _matches(n, allowed)
    ]


@dataclass
class GroundedReply:
    text: str
    source: str  # "llm" | "template"
    failures: list[str] = field(default_factory=list)


def _shape_problems(text: str) -> list[str]:
    problems = []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) > MAX_LINES:
        problems.append(f"too many lines ({len(lines)})")
    if len(text) > MAX_CHARS:
        problems.append(f"too long ({len(text)} chars)")
    return problems


def ground_reply(
    candidate: str | None,
    template: str,
    facts: Facts,
    lang: str,
    required: set[str] | frozenset[str] = frozenset(),
    on_failure: Callable[[dict], None] | None = None,
    kind: str = "",
) -> GroundedReply:
    """Use the model's text if it passes every check, else the template. Logs failures."""
    failures: list[str] = []
    if candidate is not None:
        used = set(placeholders(candidate))
        missing = sorted(set(required) - used)
        if missing:
            failures.append(f"missing placeholder(s): {', '.join(missing)}")
        try:
            filled = fill(candidate, facts, lang)
        except GroundingError as e:
            failures.append(str(e))
            filled = None
        if filled is not None:
            failures += check(filled, facts)
            failures += _shape_problems(filled)
        if not failures and filled is not None:
            return GroundedReply(filled, "llm")
        detail = {"kind": kind, "lang": lang, "problems": failures, "candidate": candidate}
        log.warning("grounding guard rejected a generated reply: %s", detail)
        if on_failure:
            on_failure(detail)

    filled = fill(template, facts, lang)
    problems = check(filled, facts)
    if problems:  # a template bug: never send it
        detail = {"kind": kind, "lang": lang, "problems": problems, "candidate": "<template>"}
        log.error("grounding guard rejected a TEMPLATE: %s", detail)
        if on_failure:
            on_failure(detail)
        raise GroundingError(f"template for {kind!r} is not grounded: {problems}")
    return GroundedReply(filled, "template", failures)
