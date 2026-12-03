"""Language detection and cultural adaptation profiles.

The intent layer is language-agnostic: it scores keywords from every locale
simultaneously and reports which locale won.  Cultural adaptation is kept
explicit and data-driven (date order, honorific, formality, currency) instead
of being hard-coded into response templates.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

SUPPORTED_LANGUAGES = ("en", "es", "fr", "de", "hi", "ta", "zh", "ar", "ja", "pt")


@dataclass(frozen=True, slots=True)
class LanguageProfile:
    code: str
    name: str
    script: str
    date_format: str
    currency: str
    honorific: str
    formality: str
    direction: str = "ltr"

    def format_date(self, ts: float) -> str:
        parts = time.localtime(ts)
        if self.date_format == "YYYY-MM-DD":
            return time.strftime("%Y-%m-%d", parts)
        if self.date_format == "DD/MM/YYYY":
            return time.strftime("%d/%m/%Y", parts)
        return time.strftime("%m/%d/%Y", parts)


PROFILES: dict[str, LanguageProfile] = {
    "en": LanguageProfile("en", "English", "Latin", "MM/DD/YYYY", "USD", "", "neutral"),
    "es": LanguageProfile("es", "Español", "Latin", "DD/MM/YYYY", "EUR", "usted", "formal"),
    "fr": LanguageProfile("fr", "Français", "Latin", "DD/MM/YYYY", "EUR", "vous", "formal"),
    "de": LanguageProfile("de", "Deutsch", "Latin", "DD.MM.YYYY", "EUR", "Sie", "formal"),
    "hi": LanguageProfile("hi", "हिन्दी", "Devanagari", "DD/MM/YYYY", "INR", "आप", "formal"),
    "ta": LanguageProfile("ta", "தமிழ்", "Tamil", "DD/MM/YYYY", "INR", "நீங்கள்", "formal"),
    "zh": LanguageProfile("zh", "中文", "Han", "YYYY-MM-DD", "CNY", "您", "formal"),
    "ar": LanguageProfile("ar", "العربية", "Arabic", "DD/MM/YYYY", "SAR", "حضرتك", "formal", "rtl"),
    "ja": LanguageProfile("ja", "日本語", "Kana/Han", "YYYY-MM-DD", "JPY", "様", "formal"),
    "pt": LanguageProfile("pt", "Português", "Latin", "DD/MM/YYYY", "BRL", "senhor", "formal"),
}

_SCRIPT_HINTS = {
    "zh": re.compile(r"[\u4e00-\u9fff]"),
    "ja": re.compile(r"[\u3040-\u30ff]"),
    "ta": re.compile(r"[\u0b80-\u0bff]"),
    "hi": re.compile(r"[\u0900-\u097f]"),
    "ar": re.compile(r"[\u0600-\u06ff]"),
}

# Imperative forms are often the only token in a short command, so stopword
# overlap alone cannot identify the locale.  Only unambiguous markers go here.
_VERB_HINTS = {
    "es": {"calcula", "abre", "lee", "escribe", "busca", "analiza", "instala", "recuerda", "explica", "ayuda", "estado"},
    "fr": {"ouvre", "écris", "cherche", "résume", "aide", "état", "installe"},
    "de": {"berechne", "öffne", "lies", "schreibe", "suche", "analysiere", "installiere", "erinnere", "erkläre", "hilfe", "zustand"},
    "pt": {"abra", "leia", "escreva", "busque", "resuma", "instale", "lembre", "ajuda"},
}

_STOPWORDS = {
    "en": {"the", "please", "and", "with", "for", "you", "can", "could", "would", "my", "is"},
    "es": {"el", "la", "por", "favor", "y", "con", "para", "puedes", "mi", "es"},
    "fr": {"le", "la", "s'il", "vous", "plait", "et", "avec", "pour", "mon", "est"},
    "de": {"der", "die", "das", "bitte", "und", "mit", "für", "kannst", "mein", "ist"},
    "pt": {"o", "a", "por", "favor", "e", "com", "para", "meu", "é"},
}


def detect_language(text: str) -> str:
    """Script first, stopword overlap second, English as the fallback."""
    for code, pattern in _SCRIPT_HINTS.items():
        if pattern.search(text):
            if code == "zh" and _SCRIPT_HINTS["ja"].search(text):
                return "ja"
            return code
    tokens = set(re.findall(r"[a-zà-ÿ']+", text.lower()))
    for code, markers in _VERB_HINTS.items():
        if tokens & markers:
            return code
    best, best_score = "en", 0.0
    for code, stops in _STOPWORDS.items():
        score = len(tokens & stops) / len(stops)
        if score > best_score:
            best, best_score = code, score
    return best


def profile(code: str) -> LanguageProfile:
    return PROFILES.get(code, PROFILES["en"])


def adapt(text: str, code: str, *, formal: bool | None = None) -> str:
    """Apply light cultural shaping to a response string."""
    prof = profile(code)
    text = text.strip()
    if not text:
        return text
    if code == "en":
        return text
    wants_formal = prof.formality == "formal" if formal is None else formal
    if wants_formal and prof.honorific and not text.startswith(prof.honorific):
        return f"{prof.honorific}, {text}"
    return text
