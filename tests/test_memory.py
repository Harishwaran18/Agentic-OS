import tempfile
import unittest
from pathlib import Path

from aether.memory import MemorySystem
from aether.memory.sync import SyncBundle, export_bundle, import_bundle


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.memory = MemorySystem(Path(self.tmp.name) / "memory.db")

    def tearDown(self):
        self.memory.close()
        self.tmp.cleanup()

    def test_episodic_record_and_reconstruct(self):
        self.memory.record("s1", "user", "request", "summarise report.md")
        self.memory.record("s1", "agent", "result", "the report covers Q3 revenue")
        timeline = self.memory.episodic.reconstruct("s1")
        self.assertEqual(len(timeline), 2)
        compressed = self.memory.episodic.compress("s1")
        self.assertIn("summarise", compressed)

    def test_semantic_graph_and_inference(self):
        self.memory.remember("aether", "is_a", "agentic operating system")
        self.memory.remember("aether", "supports", "android")
        facts = self.memory.semantic.about("aether")
        self.assertGreaterEqual(len(facts), 2)
        neighbours = self.memory.semantic.neighbors("aether")
        self.assertIn("depth1", neighbours)
        self.assertTrue(any(triple.object == "android" for triple in neighbours["depth1"]))
        self.assertIn("aether", self.memory.semantic.to_context())

    def test_procedural_skill_refinement(self):
        self.memory.learn_skill("summarise", "summarise a file", ["fs.read", "text.summarise"])
        self.memory.procedural.record_outcome("summarise", True)
        self.memory.procedural.record_outcome("summarise", False)
        skill = self.memory.procedural.get("summarise")
        self.assertIsNotNone(skill)
        self.assertEqual(skill.trials, 2)
        self.assertTrue(0.0 < skill.success_rate < 1.0)

    def test_search_returns_ranked_hits(self):
        self.memory.remember("launch", "date", "2026-09-01")
        hits = self.memory.search("when is the launch date")
        self.assertTrue(hits)
        self.assertGreater(hits[0].score, 0.0)

    def test_sync_round_trip(self):
        self.memory.remember("aether", "version", "0.9.0")
        self.memory.record("s1", "user", "request", "hello")
        bundle = export_bundle(self.memory.store, "device-a")
        raw = bundle.to_json()

        with tempfile.TemporaryDirectory() as other:
            target = MemorySystem(Path(other) / "other.db")
            try:
                counts = import_bundle(target.store, SyncBundle.from_json(raw))
                self.assertGreaterEqual(counts["episodes"], 1)
                self.assertGreaterEqual(counts["facts"], 1)
                self.assertIn("0.9.0", target.semantic.to_context())
            finally:
                target.close()


if __name__ == "__main__":
    unittest.main()
