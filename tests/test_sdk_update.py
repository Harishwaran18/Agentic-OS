import tempfile
import unittest
from pathlib import Path

from aether.sdk import AgentDefinition, DefinitionError, Marketplace, build_agent
from aether.update import Release, UpdateManager, verify_source


class DefinitionTests(unittest.TestCase):
    def test_unknown_tool_is_rejected(self):
        with self.assertRaises(DefinitionError):
            AgentDefinition(name="bad_agent", tools=["not.a.tool"]).validate()

    def test_definition_without_tools_is_rejected(self):
        with self.assertRaises(DefinitionError):
            AgentDefinition(name="empty_agent").validate()

    def test_sandboxed_agent_enforces_allow_list(self):
        definition = AgentDefinition(name="calculator_only", tools=["calc"], limits={"max_calls": 2})
        agent = build_agent(definition)
        ctx = None
        result = agent.execute("fs.read", ctx)
        self.assertFalse(result.ok)

    def test_round_trip_json(self):
        definition = AgentDefinition(
            name="writer", tools=["fs.write"], limits={"max_calls": 10}, autonomy="autonomous"
        )
        restored = AgentDefinition.from_dict(definition.to_dict())
        self.assertEqual(restored.to_dict(), definition.to_dict())

    def test_invalid_autonomy_is_rejected(self):
        with self.assertRaises(DefinitionError):
            AgentDefinition(name="loose_agent", tools=["calc"], autonomy="unbounded").validate()

    def test_prompt_length_is_bounded(self):
        with self.assertRaises(DefinitionError):
            AgentDefinition(name="chatty_agent", tools=["calc"], prompt="x" * 4001).validate()

    def test_byte_budget_is_enforced(self):
        definition = AgentDefinition(name="tiny_agent", tools=["greet"], limits={"max_bytes": 10})
        agent = build_agent(definition)
        result = agent.execute("greet", None, name="x" * 500)
        self.assertFalse(result.ok)
        self.assertIn("byte budget", result.error)

    def test_time_budget_is_enforced(self):
        definition = AgentDefinition(name="slow_agent", tools=["calc"], limits={"max_seconds": 0})
        agent = build_agent(definition)
        result = agent.execute("calc", None, expression="1+1")
        self.assertFalse(result.ok)
        self.assertIn("time budget", result.error)


class MarketplaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.market = Marketplace(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_catalogue_and_install(self):
        self.assertGreaterEqual(len(self.market.catalogue()), 4)
        result = self.market.install("research-pack")
        self.assertTrue(result["ok"])
        self.assertEqual(len(self.market.installed()), 1)
        self.assertTrue(self.market.uninstall("research-pack")["ok"])
        self.assertEqual(len(self.market.installed()), 0)

    def test_revenue_is_split(self):
        self.market.install("data-analyst")
        report = self.market.revenue_report()
        self.assertAlmostEqual(report["gross_usd"], 4.99)
        self.assertAlmostEqual(report["authors"]["Aether Labs"], 3.49)
        self.assertAlmostEqual(report["platform_usd"], 1.50)

    def test_tampered_listing_is_rejected(self):
        listing = self.market.get("research-pack")
        listing.definition["tools"].append("fs.write")
        result = self.market.install("research-pack")
        self.assertFalse(result["ok"])
        self.assertIn("signature", result["reason"])


class PatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.updater = UpdateManager(current_version="0.9.0", state_dir=Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_dangerous_patch_is_rejected(self):
        patch = self.updater.propose_patch(
            "import subprocess\ndef run():\n    subprocess.run(['sh', '-c', 'id'])\n", "escape"
        )
        result = self.updater.apply_patch(patch)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "rejected")

    def test_safe_patch_applies_and_rolls_back(self):
        patch = self.updater.propose_patch("def double(x):\n    return x * 2\n", "double a number")
        result = self.updater.apply_patch(patch)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "applied")
        self.assertTrue(Path(result["path"]).exists())
        self.assertTrue(self.updater.rollback_patch(patch.id)["ok"])
        self.assertFalse(Path(result["path"]).exists())

    def test_critical_patch_needs_human_approval(self):
        patch = self.updater.propose_patch("def f(x):\n    return x\n", "identity", critical=True)
        result = self.updater.apply_patch(patch)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "pending_approval")
        approved = self.updater.apply_patch(patch, approve=True)
        self.assertTrue(approved["ok"])

    def test_verify_source_flags_dunder_access(self):
        verification = verify_source("def f(x):\n    return x.__class__\n")
        self.assertFalse(verification.ok)


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.updater = UpdateManager(current_version="0.9.0", state_dir=Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_signed_release_stages_and_deploys(self):
        release = Release("1.0.0", notes="next")
        self.updater.publish(release)
        self.assertEqual(len(self.updater.check()), 1)
        self.assertTrue(self.updater.stage(release)["ok"])
        result = self.updater.rollout(release)
        self.assertTrue(result["ok"])
        self.assertEqual(self.updater.current_version, "1.0.0")

    def test_tampered_release_is_rejected(self):
        release = Release("1.0.0", notes="next")
        self.updater.publish(release)
        release.notes = "tampered"
        self.assertFalse(self.updater.verify(release))
        self.assertFalse(self.updater.stage(release)["ok"])

    def test_rollout_rolls_back_on_unhealthy_gate(self):
        updater = UpdateManager(
            current_version="0.9.0",
            state_dir=Path(self.tmp.name),
            health_fn=lambda cohort: {"ok": cohort < 0.5, "cohort": cohort},
        )
        release = Release("1.0.0")
        updater.publish(release)
        result = updater.rollout(release)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "rolled_back")
        self.assertEqual(updater.current_version, "0.9.0")


if __name__ == "__main__":
    unittest.main()
