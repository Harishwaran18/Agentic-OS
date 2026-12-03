"""Natural language interface: detection, intent parsing, clarification."""

from __future__ import annotations

from aether.nlu.dialogue import ClarificationDialogue, ClarificationQuestion, DialogueSession
from aether.nlu.i18n import (
    PROFILES,
    SUPPORTED_LANGUAGES,
    LanguageProfile,
    adapt,
    detect_language,
    profile,
)
from aether.nlu.intent import Interpretation, IntentParser
from aether.nlu.interpreter import NLInterpreter

__all__ = [
    "PROFILES",
    "SUPPORTED_LANGUAGES",
    "ClarificationDialogue",
    "ClarificationQuestion",
    "DialogueSession",
    "IntentParser",
    "Interpretation",
    "LanguageProfile",
    "NLInterpreter",
    "adapt",
    "detect_language",
    "profile",
]
