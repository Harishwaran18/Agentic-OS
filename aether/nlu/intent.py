"""Sub-100 ms intent parsing.

The parser is a weighted keyword scorer with regex-boosted entity extraction.
It runs in pure Python with no model call, so the median parse is tens of
microseconds; a neural classifier can be layered on top as a second opinion
without changing the output contract.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Multilingual keyword sets.  A locale only needs its verbs here; entity
# extraction is shared and script-independent.
INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "open_app": ("open", "launch", "start", "abre", "abrir", "ouvre", "ouvrir", "öffne", "खोलें", "திற", "打开", "افتح", "起動"),
    "read_file": ("read", "cat", "show file", "display file", "lee", "leer", "lis", "lire", "lies", "lesen", "पढ़", "படி", "读取", "اقرأ"),
    "write_file": ("write", "save", "create file", "append", "escribe", "escribir", "écris", "écrire", "schreibe", "schreiben", "लिख", "எழுது", "写入", "اكتب"),
    "list_dir": ("list", "ls", "dir", "files in", "folder", "directory", "lista", "lister", "auflisten", "सूची", "பட்டியல்", "列出", "اعرض"),
    "search_web": ("search", "google", "look up", "find online", "busca", "buscar", "cherche", "rechercher", "suche", "suchen", "खोज", "தேடு", "搜索", "ابحث"),
    "summarise": ("summarise", "summarize", "summary", "tl;dr", "resume", "resumir", "résume", "résumer", "zusammenfassen", "सारांश", "சுருக்க", "总结", "لخص"),
    "analyse": ("analyse", "analyze", "compare", "explain why", "analizar", "analyser", "analysieren", "विश्लेषण", "பகுப்பாய்", "分析", "حلل"),
    "calculate": ("calculate", "compute", "what is", "how much is", "calcula", "calcular", "calcule", "calculer", "berechne", "गणना", "கணக்கிடு", "计算", "احسب"),
    "run_agent": ("run agent", "delegate", "orchestrate", "use the", "agent", "ejecutar", "exécuter", "ausführen", "चलाओ", "இயக்கு", "运行", "شغل"),
    "schedule": ("schedule", "every day", "remind", "at 9", "cron", "programa", "programar", "planifie", "planifier", "plane", "planen", "अनुसूची", "திட்டமிடு", "安排", "جدول"),
    "system_status": ("status", "health", "cpu", "memory usage", "diagnose", "estado", "état", "zustand", "स्थिति", "நிலை", "状态", "الحالة"),
    "install_plugin": ("install", "plugin", "extension", "add-on", "instala", "instalar", "installe", "installer", "installiere", "installieren", "स्थापित", "நிறுவு", "安装", "ثبت"),
    "remember": ("remember that", "note that", "keep in mind", "recuerda que", "souviens-toi", "merke dir", "याद रख", "நினைவில்", "记住", "تذكر أن"),
    "recall": ("recall", "what do you remember", "what do you know", "what did we", "remind me what", "earlier", "recuerda qué", "rappelle", "erinnere", "याद है", "நினைவு", "回忆", "تذكر ما"),
    "explain": ("explain", "why did you", "how did you", "reasoning", "explica", "explique", "erkläre", "समझाओ", "விளக்கு", "解释", "اشرح"),
    "cancel": ("cancel", "stop", "abort", "never mind", "cancelar", "annuler", "abbrechen", "रद्द", "ரத்து", "取消", "إلغاء"),
    "help": ("help", "what can you do", "commands", "ayuda", "aide", "hilfe", "मदद", "உதவி", "帮助", "مساعدة"),
}

REQUIRED_SLOTS: dict[str, tuple[str, ...]] = {
    "calculate": ("expression",),
    "read_file": ("path",),
    "write_file": ("path", "content"),
    "list_dir": ("path",),
    "open_app": ("app",),
    "search_web": ("query",),
    "summarise": ("target",),
    "schedule": ("when",),
    "install_plugin": ("plugin",),
    "remember": ("fact",),
}

_PATH_RE = re.compile(r"(?:~?/(?:[\w.\-]+/)*[\w.\-]*|[A-Za-z]:\\[^\s\"']+|\.{1,2}/[\w.\-/]+)")
_FILENAME_RE = re.compile(
    r"\b[\w\-]+\.(?:pdf|txt|md|csv|json|ya?ml|docx?|xlsx?|pptx?|png|jpe?g|log|py|rs|go|java|kt)\b",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://[^\s\"'<>]+")
_QUOTED_RE = re.compile(r"[\"'“”‘’](.+?)[\"'“”‘’]")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_DURATION_RE = re.compile(
    r"\b(?:in|after|every)\s+(\d+)\s*(second|seconds|minute|minutes|hour|hours|day|days|week|weeks)\b",
    re.IGNORECASE,
)
_APP_RE = re.compile(r"\b(?:app|application|program|browser|editor|terminal|calculator|photos)\b", re.IGNORECASE)
_EXPR_RE = re.compile(r"[-+]?\d[\d\s+\-*/().%]*\d|\d")
_PLUGIN_RE = re.compile(r"\b(?:plugin|extension|add-on|package)\s+([a-z0-9][\w.-]{1,40})", re.IGNORECASE)
_INSTALL_RE = re.compile(r"\b(?:install|instala|installe|installiere)\s+(?:the\s+)?([a-z0-9][\w.-]{1,40})", re.IGNORECASE)
_PLUGIN_STOPWORDS = {"it", "this", "that", "the", "a", "an", "plugin", "extension", "package", "please"}
_URGENCY_RE = re.compile(r"\b(urgent|asap|immediately|now|critical)\b", re.IGNORECASE)
_NEGATION_RE = re.compile(r"\b(don't|do not|never|avoid|without|not)\b", re.IGNORECASE)


@dataclass
class Interpretation:
    text: str
    intent: str
    confidence: float
    language: str
    entities: dict[str, Any] = field(default_factory=dict)
    alternatives: list[tuple[str, float]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    urgency: float = 0.0
    negated: bool = False
    latency_ms: float = 0.0
    explanation: str = ""
    degraded: bool = False

    @property
    def is_confident(self) -> bool:
        return self.confidence >= 0.55 and not self.missing

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "intent": self.intent,
            "confidence": round(self.confidence, 3),
            "language": self.language,
            "entities": self.entities,
            "alternatives": [(name, round(score, 3)) for name, score in self.alternatives],
            "missing": self.missing,
            "urgency": round(self.urgency, 3),
            "negated": self.negated,
            "latency_ms": round(self.latency_ms, 3),
            "explanation": self.explanation,
            "degraded": self.degraded,
        }


class IntentParser:
    def __init__(self, language: str = "auto") -> None:
        self.language = language
        self._compiled = {
            name: tuple(_keyword_pattern(k) for k in keys) for name, keys in INTENT_KEYWORDS.items()
        }

    def parse(self, text: str, language: str | None = None) -> Interpretation:
        from aether.nlu.i18n import detect_language

        lang = language or (detect_language(text) if self.language == "auto" else self.language)
        scores: dict[str, float] = {}
        evidence: dict[str, list[str]] = {}
        for name, patterns in self._compiled.items():
            hits = [
                keyword
                for keyword, pattern in zip(INTENT_KEYWORDS[name], patterns)
                if pattern.search(text)
            ]
            if hits:
                # Longer phrases are more specific, so they outweigh single verbs.
                specificity = max(len(k) for k in hits)
                scores[name] = min(1.0, 0.45 + 0.10 * (len(hits) - 1) + 0.02 * specificity)
                evidence[name] = hits

        entities = self.extract_entities(text)
        entities = self._complete_entities(entities, text)

        if not scores:
            intent, confidence = self._fallback(text, entities)
            scores = {intent: confidence}

        adjusted: dict[str, float] = {}
        missing_by_intent: dict[str, list[str]] = {}
        for name, score in scores.items():
            missing = [slot for slot in REQUIRED_SLOTS.get(name, ()) if not entities.get(slot)]
            missing_by_intent[name] = missing
            bonus = 0.10 if REQUIRED_SLOTS.get(name) and not missing else 0.0
            adjusted[name] = max(0.0, score - 0.08 * len(missing) + bonus)

        ranked = sorted(adjusted.items(), key=lambda kv: (kv[1], len(evidence.get(kv[0], []))), reverse=True)
        intent, confidence = ranked[0]
        missing = missing_by_intent[intent]

        return Interpretation(
            text=text,
            intent=intent,
            confidence=round(min(1.0, confidence), 3),
            language=lang,
            entities=entities,
            alternatives=[(name, round(score, 3)) for name, score in ranked[1:4]],
            missing=missing,
            urgency=1.0 if _URGENCY_RE.search(text) else 0.0,
            negated=bool(_NEGATION_RE.search(text)),
            explanation=self._explain(intent, evidence.get(intent, []), entities, missing),
        )

    def _complete_entities(self, entities: dict[str, Any], text: str) -> dict[str, Any]:
        entities = dict(entities)
        entities.setdefault("text", text)
        if "path" in entities:
            entities.setdefault("target", entities["path"])
        if "quoted" in entities:
            entities.setdefault("query", entities["quoted"])
        if "app" not in entities and (match := _APP_RE.search(text)):
            entities["app"] = match.group(0)
        if "query" not in entities and re.search(r"\b(search|google|look up|find)\b", text, re.IGNORECASE):
            entities["query"] = _clean_query(text)
        if "fact" not in entities and re.search(r"\b(remember|note)\b", text, re.IGNORECASE):
            entities["fact"] = re.sub(
                r"^\s*(please\s+)?(remember(\s+that)?|note(\s+that)?)\s*", "", text, flags=re.IGNORECASE
            ).strip()
        return entities

    # -- helpers ----------------------------------------------------------
    def extract_entities(self, text: str) -> dict[str, Any]:
        entities: dict[str, Any] = {}
        if match := _PATH_RE.search(text):
            entities["path"] = match.group(0)
        elif match := _FILENAME_RE.search(text):
            entities["path"] = match.group(0)
        if match := _URL_RE.search(text):
            entities["url"] = match.group(0)
        if match := _QUOTED_RE.search(text):
            entities["quoted"] = match.group(1).strip()
        if match := _EMAIL_RE.search(text):
            entities["email"] = match.group(0)
        if match := _DURATION_RE.search(text):
            entities["when"] = f"{match.group(1)} {match.group(2)}"
            entities["duration"] = int(match.group(1)) * _SECONDS[match.group(2).rstrip("s")]
        if numbers := re.findall(r"\b\d+(?:\.\d+)?\b", text):
            entities["numbers"] = [float(n) for n in numbers]
        if match := _EXPR_RE.search(text):
            candidate = match.group(0).strip()
            if any(op in candidate for op in "+-*/%"):
                entities["expression"] = candidate
        if match := _PLUGIN_RE.search(text):
            entities["plugin"] = match.group(1)
        elif match := _INSTALL_RE.search(text):
            candidate = match.group(1).lower()
            if candidate not in _PLUGIN_STOPWORDS:
                entities["plugin"] = candidate
        return entities

    def _fallback(self, text: str, entities: dict[str, Any]) -> tuple[str, float]:
        stripped = text.strip()
        if stripped.endswith("?"):
            return "analyse", 0.42
        if "path" in entities:
            return "read_file", 0.45
        if len(stripped.split()) <= 3:
            return "smalltalk", 0.55
        return "analyse", 0.4

    def _explain(self, intent: str, hits: list[str], entities: dict[str, Any], missing: list[str]) -> str:
        parts = [f"matched {len(hits)} keyword(s) for '{intent}'"]
        if entities:
            parts.append("entities: " + ", ".join(sorted(entities)))
        if missing:
            parts.append("missing slots: " + ", ".join(missing))
        return "; ".join(parts)


_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    escaped = re.escape(keyword)
    if keyword[:1].isascii() and keyword[-1:].isascii():
        return re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


def _clean_query(text: str) -> str:
    cleaned = re.sub(
        r"^(?:please\s+)?(?:search|google|look up|find)\s+(?:for\s+)?", "", text.strip(), flags=re.IGNORECASE
    )
    return cleaned.strip().rstrip("?.!")
