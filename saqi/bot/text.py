"""Deterministic text handling: digits in three scripts, language detection, commands.

Everything here is pure (no I/O) so it can be unit-tested in all three languages. The
language model is only asked about a message when these parsers find nothing.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

Lang = str  # "en" | "ar" | "hi"
LANGS: tuple[str, ...] = ("en", "ar", "hi")

# Arabic-Indic (U+0660..), Extended Arabic-Indic / Persian (U+06F0..) and Devanagari (U+0966..)
_DIGIT_MAP = {
    **{chr(0x0660 + i): str(i) for i in range(10)},
    **{chr(0x06F0 + i): str(i) for i in range(10)},
    **{chr(0x0966 + i): str(i) for i in range(10)},
    "٫": ".",  # ARABIC DECIMAL SEPARATOR
    "٬": ",",  # ARABIC THOUSANDS SEPARATOR
    "،": ",",  # ARABIC COMMA
}
_TRANS = str.maketrans(_DIGIT_MAP)
# Bidi marks we add to Arabic replies, and zero-width characters phones sometimes insert.
_INVISIBLE = dict.fromkeys(map(ord, "‎‏​‌‍⁦⁧⁨⁩"))


def normalize_digits(text: str) -> str:
    """Map Arabic-Indic and Devanagari digits (and Arabic separators) to ASCII."""
    return text.translate(_TRANS)


def clean(text: str) -> str:
    """NFC, ASCII digits, no invisible marks, single spaces, stripped."""
    text = unicodedata.normalize("NFC", text or "").translate(_INVISIBLE)
    text = normalize_digits(text)
    return re.sub(r"\s+", " ", text).strip()


def detect_script_language(text: str) -> Lang | None:
    """'ar' if the text has Arabic letters, 'hi' if it has Devanagari, else None.

    Latin text is not taken as a sign of English here: a short "hi" or "ok" says nothing.
    """
    for ch in text:
        cp = ord(ch)
        arabic = 0x0600 <= cp <= 0x06FF or 0x0750 <= cp <= 0x077F or 0xFB50 <= cp <= 0xFEFF
        if arabic and ch.isalpha():
            return "ar"
        if 0x0900 <= cp <= 0x097F and ch.isalpha():
            return "hi"
    return None


# A number as people type it: 48,312 / 48312 / 7.2 / 7,2 (decimal comma) / .5
_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?|\.\d+)(?![\w])")


def parse_number_token(token: str) -> float | None:
    token = normalize_digits(token.strip())
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", token):
        return float(token.replace(",", ""))
    if re.fullmatch(r"\d+,\d{1,2}", token):  # decimal comma, e.g. "7,2"
        return float(token.replace(",", "."))
    if re.fullmatch(r"\d+(?:\.\d+)?|\.\d+", token):
        return float(token)
    return None


# A unit typed against its number ("4000m2", "15m3/h"): split them so the number is seen.
_STUCK_UNIT = re.compile(
    r"(\d)(?=(?:m2|m²|m3|m³|sqm|ha\b|hectares?|dunums?|donums?|palms?|l/s|l/min|lpm|gpm"
    r"|م2|م²|م3|م³|متر|هكتار|دونم))",
    re.I,
)


def find_numbers(text: str) -> list[float]:
    """All numbers a person typed, in order. Digits in any of the three scripts."""
    out: list[float] = []
    for m in _NUM.finditer(_STUCK_UNIT.sub(r"\1 ", normalize_digits(text))):
        v = parse_number_token(m.group(1))
        if v is not None:
            out.append(v)
    return out


# ----------------------------------------------------------------------------------------------
# Commands
# ----------------------------------------------------------------------------------------------

# Words are matched case-insensitively against the whole message (or its first word for
# commands that take an argument). English keywords work in every language.
COMMAND_WORDS: dict[str, tuple[str, ...]] = {
    "help": ("help", "menu", "?", "مساعدة", "مساعده", "القائمة", "مدد", "मदद", "सहायता", "madad"),
    "status": ("status", "الحالة", "حالة", "حالتي", "स्थिति", "स्टेटस"),
    "lang": ("lang", "language", "اللغة", "لغة", "भाषा"),
    "reset": ("reset", "restart", "إعادة", "اعادة", "إعادة ضبط", "ابدأ من جديد",
              "रीसेट", "फिर से शुरू"),
    "delete": ("delete", "حذف", "احذف", "امسح", "हटाओ", "हटाएं", "डिलीट"),
    "yes": (
        "yes", "y", "ok", "okay", "correct", "yep", "yeah", "👍", "✅",
        "نعم", "ايوه", "أيوه", "اي", "أجل", "صح", "صحيح", "تمام", "اوكي",
        "हाँ", "हां", "हा", "जी", "जी हाँ", "सही", "ठीक", "haan", "ha", "sahi",
    ),
    "no": ("no", "n", "wrong", "nope", "لا", "خطأ", "غلط", "नहीं", "नही", "गलत", "nahi"),
    "demo": ("demo", "تجربة", "تجربه", "ديمو", "عرض", "डेमो"),
    "setup": ("setup", "set up", "إعداد", "اعداد", "مزرعتي", "सेटअप", "मेरा खेत"),
    "sample": ("sample", "sample photo", "عينة", "عينه", "صورة تجريبية", "नमूना", "सैंपल"),
}
ARG_COMMANDS: dict[str, tuple[str, ...]] = {
    "simulate": ("simulate", "sim", "محاكاة", "محاكاه", "सिमुलेट", "सिम्युलेट"),
    "ec": ("ec", "ملوحة", "الملوحة", "ملوحه", "लवणता", "ईसी"),
}

LANGUAGE_CHOICES: dict[str, tuple[str, ...]] = {
    "en": ("1", "english", "eng", "en", "انجليزي", "إنجليزي", "الإنجليزية", "अंग्रेज़ी", "अंग्रेजी"),
    "ar": ("2", "arabic", "ar", "العربية", "عربي", "عربى", "العربيه", "अरबी"),
    "hi": ("3", "hindi", "hi", "हिन्दी", "हिंदी", "هندي", "الهندية"),
}


@dataclass(frozen=True)
class Command:
    name: str
    number: float | None = None
    unit: str | None = None  # for EC: "us_cm" | "ms_cm" | "ds_m" | None
    has_arg: bool = False  # the user typed something after the command word


def _norm_word(text: str) -> str:
    return clean(text).lower().strip(" .!،,؟?")


_EC_UNITS = (
    (re.compile(r"(µ|μ|u|micro)\s*s\s*/?\s*cm|ميكرو|माइक्रो", re.I), "us_cm"),
    (re.compile(r"ms\s*/?\s*cm|ملي\s*سيمنز", re.I), "ms_cm"),
    (re.compile(r"ds\s*/?\s*m|ديسي\s*سيمنز", re.I), "ds_m"),
)


def parse_command(text: str) -> Command | None:
    """Recognise a command in any of the three languages. None if the text is not one."""
    if clean(text) == "?":
        return Command("help")
    t = _norm_word(text)
    if not t:
        return None
    for name, words in COMMAND_WORDS.items():
        if t in words:
            return Command(name)
    for name, words in ARG_COMMANDS.items():
        word = next((w for w in words if t == w or t.startswith(w + " ")), None)
        if word is None:
            # "EC7.2" / "SIMULATE41" without a space
            word = next(
                (w for w in words if t.startswith(w) and re.match(r"\d", t[len(w):] or "x")), None
            )
            if word is None:
                continue
        arg = t[len(word):].strip(" :=")
        nums = find_numbers(arg)
        unit = None
        if name == "ec":
            for rx, code in _EC_UNITS:
                if rx.search(arg):
                    unit = code
                    break
        return Command(name, nums[0] if nums else None, unit, has_arg=bool(arg))
    return None


def parse_language_choice(text: str) -> Lang | None:
    t = _norm_word(text)
    for lang, words in LANGUAGE_CHOICES.items():
        if t in words:
            return lang
    return None


# ----------------------------------------------------------------------------------------------
# Setup answers (deterministic first; the language model only if these return None)
# ----------------------------------------------------------------------------------------------

CROP_WORDS: dict[str, tuple[str, ...]] = {
    "date_palm": ("palm", "palms", "date", "dates", "nakhl", "نخل", "نخيل", "نخلة", "نخله", "تمر",
                  "खजूर", "ताड़"),
    "tomato": ("tomato", "tomatoes", "طماطم", "طماط", "بندورة", "टमाटर"),
    "cucumber": ("cucumber", "cucumbers", "خيار", "खीरा", "ककड़ी"),
    "rhodes_grass": ("rhodes", "grass", "forage", "fodder", "رودس", "علف", "حشيش", "برسيم",
                     "घास", "चारा"),
}
IRRIGATION_WORDS: dict[str, tuple[str, ...]] = {
    "drip": ("1", "drip", "trickle", "تنقيط", "بالتنقيط", "نقط", "ड्रिप", "टपक"),
    "bubbler": ("2", "bubbler", "bubblers", "فقاعات", "ببلر", "نافورة", "बबलर"),
    "flood": ("3", "flood", "basin", "furrow", "غمر", "بالغمر", "أحواض", "बाढ़", "बाढ", "फ्लड"),
}
LOCATION_CHOICES: dict[str, tuple[str, ...]] = {
    "mezairaa": ("1", "mezairaa", "mezaira'a", "mezaira", "liwa", "مزيرعة", "المزيرعة", "ليوا",
                 "मज़ैरा", "मजैरा", "लिवा"),
    "madinat_zayed": ("2", "madinat zayed", "zayed city", "madinat", "مدينة زايد", "زايد",
                      "मदीनत ज़ायद", "मदीनत जायद"),
    "ghayathi": ("3", "ghayathi", "غياثي", "الغياثي", "ग़याथी", "गयाथी"),
}

# Area units -> m2 per unit
_AREA_UNITS = (
    (re.compile(r"hectares?|\bha\b|هكتار|हेक्टेयर", re.I), 10_000.0),
    (re.compile(r"dunums?|donums?|دونم|دنم|दुनम", re.I), 1_000.0),
    (re.compile(r"m2|m²|sq\.?\s*m|square\s*met|sqm|متر\s*مربع|م2|م²|वर्ग\s*मीटर", re.I), 1.0),
)


@dataclass(frozen=True)
class CropAnswer:
    crop: str
    palms: int | None = None
    area_m2: float | None = None


def _match_choice(text: str, table: dict[str, tuple[str, ...]]) -> str | None:
    t = _norm_word(text)
    for key, words in table.items():
        if t in words:
            return key
    for key, words in table.items():
        for w in words:
            if len(w) > 1 and not w.isdigit() and re.search(rf"(?<!\w){re.escape(w)}(?!\w)", t):
                return key
    return None


def parse_crop_answer(text: str) -> CropAnswer | None:
    """'200 date palms' / 'نخيل 200' / 'tomato 5000 m2' / '2 hectares rhodes grass'."""
    t = clean(text).lower()
    crop = None
    for key, words in CROP_WORDS.items():
        if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", t) for w in words):
            crop = key
            break
    if crop is None:
        return None
    nums = find_numbers(t)
    if not nums:
        return None
    for rx, factor in _AREA_UNITS:
        if rx.search(t):
            return CropAnswer(crop, area_m2=nums[0] * factor)
    if crop == "date_palm" and nums[0] == int(nums[0]) and nums[0] >= 1:
        return CropAnswer(crop, palms=int(nums[0]))
    return None  # a vegetable or grass count without an area unit is ambiguous: ask again


def names_area_crop(text: str) -> bool:
    """True if the message names a crop that must be given as an area, not a plant count."""
    t = clean(text).lower()
    return any(
        re.search(rf"(?<!\w){re.escape(w)}(?!\w)", t)
        for crop, words in CROP_WORDS.items()
        if crop != "date_palm"
        for w in words
    )


_UNKNOWN_ANSWER = re.compile(
    r"\b(?:skip|idk|not sure|no idea|unknown|do ?n['’]?t know|do not know)\b"
    r"|لا ?[اأ]عرف|ما ?[اأ]عرف|ما ?[اأ]دري|مش عارف|تخطي"
    r"|पता नहीं|नहीं पता|मालूम नहीं|नहीं मालूम|pata nahi",
    re.I,
)


def says_unknown(text: str) -> bool:
    """'I don't know' / 'skip' in any of the three languages."""
    return bool(_UNKNOWN_ANSWER.search(clean(text)))


_UNIT_ANSWERS = {
    "m3": ("1", "m3", "m³", "cubic metres", "cubic meters", "متر مكعب", "घन मीटर"),
    "l": ("2", "l", "litre", "litres", "liter", "liters", "لتر", "ليتر", "लीटर"),
    "us_gal": ("3", "gal", "gallon", "gallons", "us gallons", "غالون", "جالون", "गैलन"),
}


def parse_unit_answer(text: str) -> str | None:
    """Answer to 'which unit does your meter count in?' (a button, its number or a word)."""
    t = _norm_word(text)
    return next((unit for unit, words in _UNIT_ANSWERS.items() if t in words), None)


def parse_irrigation_answer(text: str) -> str | None:
    return _match_choice(text, IRRIGATION_WORDS)


def parse_location_answer(text: str) -> str | None:
    return _match_choice(text, LOCATION_CHOICES)


_FLOW_UNITS = (
    (re.compile(r"l\s*/\s*s|lps|litres?\s*(per|a|/)\s*s|liters?\s*(per|a|/)\s*s|لتر\s*/?\s*ث"
                r"|लीटर\s*/?\s*सेकंड", re.I), 3.6, "l/s"),
    (re.compile(r"l\s*/\s*min|lpm|litres?\s*(per|a|/)\s*min|liters?\s*(per|a|/)\s*min"
                r"|لتر\s*/?\s*د|लीटर\s*/?\s*मिनट", re.I), 0.06, "l/min"),
    (re.compile(r"gpm|gallons?\s*(per|a|/)\s*min", re.I), 0.227124, "US gpm"),
)


def parse_flow_answer(text: str) -> tuple[float, float, str] | None:
    """Pump flow in m3/h from '15', '15 m3/h', '4 l/s'. Returns (m3_per_h, typed, unit)."""
    nums = find_numbers(text)
    if not nums:
        return None
    typed = nums[0]
    for rx, factor, label in _FLOW_UNITS:
        if rx.search(clean(text)):
            return typed * factor, typed, label
    return typed, typed, "m3/h"


def number_in_text(value: float, text: str, rel_tol: float = 1e-6) -> bool:
    """Input grounding: a number the language model pulled out must be one the user typed."""
    return any(abs(v - value) <= rel_tol * max(1.0, abs(value)) for v in find_numbers(text))


def has_digits(text: str) -> bool:
    return bool(re.search(r"\d", normalize_digits(text)))
