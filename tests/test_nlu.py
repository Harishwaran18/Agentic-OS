import json
import time
import unittest

from aether.nlu.intent import IntentParser
from aether.nlu.interpreter import NLInterpreter


class IntentTests(unittest.TestCase):
    def setUp(self):
        self.parser = IntentParser("auto")

    def test_english_intents(self):
        cases = {
            "summarise report.md": "summarise",
            "calculate 2+3*4": "calculate",
            "system status": "system_status",
            "what do you remember about the launch": "recall",
            "remember that the launch is in september": "remember",
            "help": "help",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.parser.parse(text).intent, expected)

    def test_entities_are_extracted(self):
        parsed = self.parser.parse("summarise report.md")
        blob = json.dumps(parsed.entities)
        self.assertIn("report.md", blob)
        calc = self.parser.parse("calculate 18*24+96")
        self.assertEqual(calc.entities.get("expression"), "18*24+96")
        plugin = self.parser.parse("install plugin data-analyst")
        self.assertEqual(plugin.entities.get("plugin"), "data-analyst")

    def test_multilingual_intents(self):
        self.assertEqual(self.parser.parse("resumir informe.md").intent, "summarise")
        self.assertEqual(self.parser.parse("总结 report.md").intent, "summarise")
        self.assertEqual(self.parser.parse("estado del sistema").intent, "system_status")
        self.assertIn(self.parser.parse("总结 report.md").language, {"zh", "en"})

    def test_imperative_forms_identify_language(self):
        cases = {
            "calcula 12*12": ("calculate", "es"),
            "berechne 12*12": ("calculate", "de"),
            "instala research-pack": ("install_plugin", "es"),
        }
        for text, (intent, language) in cases.items():
            with self.subTest(text=text):
                parsed = self.parser.parse(text)
                self.assertEqual(parsed.intent, intent)
                self.assertEqual(parsed.language, language)

    def test_install_without_the_word_plugin_fills_the_slot(self):
        parsed = self.parser.parse("install data-analyst")
        self.assertEqual(parsed.intent, "install_plugin")
        self.assertEqual(parsed.entities.get("plugin"), "data-analyst")
        self.assertEqual(parsed.missing, [])

    def test_unknown_text_is_not_overconfident(self):
        parsed = self.parser.parse("the weather on mars is probably cold")
        self.assertLess(parsed.confidence, 0.8)


class DialogueTests(unittest.TestCase):
    def test_missing_slot_triggers_clarification(self):
        interpreter = NLInterpreter()
        interp, session = interpreter.begin("list files")
        self.assertIsNotNone(session)
        self.assertIn("path", interp.missing)
        question = session.next_question()
        self.assertIsNotNone(question)
        self.assertTrue(question.prompt)
        answered = session.answer("docs")
        self.assertTrue(session.done)
        self.assertIn("docs", json.dumps(answered.entities))

    def test_latency_budget(self):
        interpreter = NLInterpreter(budget_ms=100.0)
        samples = []
        for index in range(200):
            started = time.perf_counter()
            interpreter.interpret(f"summarise report-{index}.md")
            samples.append((time.perf_counter() - started) * 1000)
        average = sum(samples) / len(samples)
        self.assertLess(average, 100.0)
        self.assertLess(interpreter.stats()["p95_ms"], 100.0)


if __name__ == "__main__":
    unittest.main()
