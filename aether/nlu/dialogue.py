"""Multi-turn disambiguation with generated clarification questions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aether.nlu.intent import Interpretation, IntentParser

_PROMPTS: dict[str, dict[str, str]] = {
    "path": {
        "en": "Which file or folder do you mean?",
        "es": "¿A qué archivo o carpeta te refieres?",
        "fr": "Quel fichier ou dossier voulez-vous dire ?",
        "de": "Welche Datei oder welchen Ordner meinen Sie?",
        "hi": "आप किस फ़ाइल या फ़ोल्डर की बात कर रहे हैं?",
        "ta": "எந்த கோப்பு அல்லது கோப்பகம் என்பதைக் கூறுங்கள்?",
        "zh": "你指的是哪个文件或文件夹？",
        "ar": "أي ملف أو مجلد تقصد؟",
    },
    "content": {
        "en": "What should I write?",
        "es": "¿Qué debo escribir?",
        "fr": "Que dois-je écrire ?",
        "de": "Was soll ich schreiben?",
        "hi": "मैं क्या लिखूँ?",
        "ta": "நான் என்ன எழுத வேண்டும்?",
        "zh": "我应该写什么？",
        "ar": "ماذا أكتب؟",
    },
    "app": {
        "en": "Which application should I open?",
        "es": "¿Qué aplicación debo abrir?",
        "fr": "Quelle application dois-je ouvrir ?",
        "de": "Welche Anwendung soll ich öffnen?",
        "hi": "मैं कौन-सा ऐप खोलूँ?",
        "ta": "எந்த செயலியைத் திறக்க வேண்டும்?",
        "zh": "要打开哪个应用？",
        "ar": "أي تطبيق أفتح؟",
    },
    "query": {
        "en": "What exactly should I search for?",
        "es": "¿Qué debo buscar exactamente?",
        "fr": "Que dois-je rechercher exactement ?",
        "de": "Wonach genau soll ich suchen?",
        "hi": "मैं ठीक-ठीक क्या खोजूँ?",
        "ta": "சரியாக எதைத் தேட வேண்டும்?",
        "zh": "具体要搜索什么？",
        "ar": "عمّ أبحث بالتحديد؟",
    },
    "target": {
        "en": "What should I summarise?",
        "es": "¿Qué debo resumir?",
        "fr": "Que dois-je résumer ?",
        "de": "Was soll ich zusammenfassen?",
        "hi": "मैं किसका सारांश दूँ?",
        "ta": "எதைச் சுருக்க வேண்டும்?",
        "zh": "要总结什么？",
        "ar": "ماذا ألخص؟",
    },
    "when": {
        "en": "When should this run?",
        "es": "¿Cuándo debe ejecutarse?",
        "fr": "Quand cela doit-il s'exécuter ?",
        "de": "Wann soll das laufen?",
        "hi": "यह कब चलना चाहिए?",
        "ta": "இது எப்போது இயங்க வேண்டும்?",
        "zh": "什么时候执行？",
        "ar": "متى ينفَّذ؟",
    },
    "plugin": {
        "en": "Which plugin should I install?",
        "es": "¿Qué complemento debo instalar?",
        "fr": "Quel plugin dois-je installer ?",
        "de": "Welches Plugin soll ich installieren?",
        "hi": "मैं कौन-सा प्लगइन स्थापित करूँ?",
        "ta": "எந்த செருகுநிரலை நிறுவ வேண்டும்?",
        "zh": "要安装哪个插件？",
        "ar": "أي إضافة أثبّت؟",
    },
    "fact": {
        "en": "What fact should I remember?",
        "es": "¿Qué dato debo recordar?",
        "fr": "Quel fait dois-je retenir ?",
        "de": "Welche Tatsache soll ich mir merken?",
        "hi": "मैं कौन-सी बात याद रखूँ?",
        "ta": "எந்த தகவலை நினைவில் வைக்க வேண்டும்?",
        "zh": "要记住什么？",
        "ar": "ما المعلومة التي أتذكرها؟",
    },
}

_OPTIONS: dict[str, list[str]] = {
    "path": ["~/Documents", "./", "~/Downloads"],
    "app": ["browser", "editor", "terminal", "calculator"],
    "when": ["in 1 hour", "tomorrow at 09:00", "every day at 08:00"],
    "plugin": ["research-pack", "data-analyst", "system-ops", "memory-curator"],
}


@dataclass(frozen=True, slots=True)
class ClarificationQuestion:
    slot: str
    prompt: str
    options: list[str] = field(default_factory=list)

    def render(self) -> str:
        if not self.options:
            return self.prompt
        return self.prompt + "  (" + " / ".join(self.options) + ")"


class ClarificationDialogue:
    def __init__(self, memory: Any | None = None) -> None:
        self.memory = memory

    def question_for(self, interp: Interpretation) -> ClarificationQuestion | None:
        if not interp.missing:
            return None
        slot = interp.missing[0]
        prompt = _PROMPTS.get(slot, {}).get(interp.language) or _PROMPTS[slot]["en"]
        return ClarificationQuestion(slot=slot, prompt=prompt, options=self._options(slot, interp))

    def _options(self, slot: str, interp: Interpretation) -> list[str]:
        if slot == "path" and self.memory is not None:
            seen: list[str] = []
            for hit in self.memory.search(interp.text, k=8):
                path = hit.meta.get("path") if isinstance(hit.meta, dict) else None
                if path and path not in seen:
                    seen.append(path)
            if seen:
                return seen[:3]
        return _OPTIONS.get(slot, [])


class DialogueSession:
    """One disambiguation conversation, one missing slot at a time."""

    def __init__(self, interp: Interpretation, dialogue: ClarificationDialogue, parser: IntentParser) -> None:
        self.interp = interp
        self.dialogue = dialogue
        self.parser = parser
        self.turns = 0
        self.history: list[tuple[str, str]] = []

    @property
    def done(self) -> bool:
        return not self.interp.missing

    def next_question(self) -> ClarificationQuestion | None:
        return self.dialogue.question_for(self.interp)

    def answer(self, text: str) -> Interpretation:
        question = self.next_question()
        if question is None:
            return self.interp
        slot = question.slot
        self.history.append((slot, text))
        self.turns += 1

        extracted = self.parser.extract_entities(text)
        value = _pick_value(slot, extracted, text)
        self.interp.entities[slot] = value
        if slot == "path":
            self.interp.entities.setdefault("target", value)
        self.interp.missing = [s for s in self.interp.missing if s != slot]
        self.interp.confidence = min(1.0, self.interp.confidence + 0.2)
        self.interp.explanation += f"; clarified {slot}='{value}'"
        return self.interp


def _pick_value(slot: str, extracted: dict[str, Any], text: str) -> str:
    if slot == "path" and "path" in extracted:
        return extracted["path"]
    if slot == "query" and "quoted" in extracted:
        return extracted["quoted"]
    if slot == "when" and "when" in extracted:
        return extracted["when"]
    return text.strip().strip("'\"")
