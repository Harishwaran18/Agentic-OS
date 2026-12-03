import json
import unittest

from tests.helpers import runtime


class RuntimeTests(unittest.TestCase):
    def test_public_api_contract(self):
        with runtime() as rt:
            self.assertTrue(rt.started)
            result = rt.ask("calculate 6*7")
            self.assertTrue(result.ok)
            self.assertEqual(result.intent, "calculate")
            self.assertIn("42", result.text)

    def test_status_and_health_expose_every_subsystem(self):
        with runtime() as rt:
            status = rt.status()
            for key in ("platform", "memory", "security", "kernel", "hal", "resources", "scheduler", "selfheal", "agents", "updates"):
                self.assertIn(key, status)
            health = rt.health()
            self.assertTrue(health["ok"])
            self.assertTrue(health["components"]["audit_chain"]["ok"])
            self.assertTrue(health["components"]["formal_model"]["ok"])

    def test_remember_then_recall(self):
        with runtime() as rt:
            first = rt.ask("remember that the launch date is 2026-09-01")
            self.assertTrue(first.ok)
            second = rt.ask("what do you remember about launch")
            self.assertTrue(second.ok)
            self.assertIn("launch", second.text.lower())

    def test_explain_replays_reasoning(self):
        with runtime() as rt:
            rt.ask("calculate 2+2*10")
            explanation = rt.ask("explain")
            self.assertTrue(explanation.ok)
            self.assertEqual(explanation.kind, "explanation")
            self.assertTrue(explanation.text)

    def test_clarification_round_trip(self):
        with runtime() as rt:
            first = rt.ask("list files")
            self.assertEqual(first.kind, "clarification")
            self.assertEqual(first.output["slot"], "path")
            second = rt.ask("docs")
            self.assertNotEqual(second.kind, "clarification")
            self.assertTrue(second.ok)

    def test_supervised_high_risk_asks_for_approval(self):
        with runtime(autonomy="supervised") as rt:
            result = rt.ask("install plugin data-analyst")
            self.assertEqual(result.kind, "approval")
            self.assertTrue(result.pending_approval)
            self.assertEqual(result.pending_approval[0]["risk"], "HIGH")

    def test_approval_lets_the_action_run(self):
        with runtime(autonomy="supervised") as rt:
            result = rt.ask("install plugin data-analyst", approve=True)
            self.assertTrue(result.ok)
            self.assertEqual(len(rt.marketplace.installed()), 1)

    def test_recall_does_not_return_the_query_itself(self):
        with runtime() as rt:
            rt.ask("remember that the demo codename is helios")
            result = rt.ask("what do you remember about the demo codename")
            self.assertTrue(result.ok)
            self.assertIn("helios", result.text.lower())
            self.assertNotIn("what do you remember", result.text.lower())

    def test_language_is_detected_by_default(self):
        with runtime() as rt:
            result = rt.ask("calcula 12*12")
            self.assertEqual(result.intent, "calculate")
            self.assertEqual(result.language, "es")
            self.assertTrue(result.ok)

    def test_install_name_only_still_gates_and_installs(self):
        with runtime(autonomy="supervised") as rt:
            first = rt.ask("install data-analyst")
            self.assertEqual(first.kind, "approval")
            second = rt.ask("install data-analyst", approve=True)
            self.assertTrue(second.ok)
            self.assertIn("data_analyst", [a.name for a in rt.registry.all()])

    def test_autonomous_mode_does_not_prompt(self):
        with runtime(autonomy="autonomous") as rt:
            result = rt.ask("install plugin research-pack")
            self.assertTrue(result.ok)
            self.assertFalse(result.pending_approval)

    def test_state_sync_between_devices(self):
        with runtime() as phone:
            phone.ask("remember that the project codename is helios")
            bundle = phone.export_state()
            self.assertIn("helios", bundle)
            with runtime() as laptop:
                counts = laptop.import_state(bundle)
                self.assertGreaterEqual(counts["facts"], 1)
                self.assertIn("helios", laptop.memory.semantic.to_context())

    def test_plugin_install_registers_agent_live(self):
        with runtime() as rt:
            result = rt.install_plugin("research-pack")
            self.assertTrue(result["ok"])
            names = [agent.name for agent in rt.registry.all()]
            self.assertIn("research_pack", names)

    def test_state_sync_rejects_unknown_bundle_version(self):
        with runtime() as rt:
            with self.assertRaises(Exception):
                rt.import_state(json.dumps({"device": "x", "version": 99}))


if __name__ == "__main__":
    unittest.main()
