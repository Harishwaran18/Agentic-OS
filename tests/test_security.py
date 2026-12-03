import tempfile
import unittest
from pathlib import Path

from aether.security.anomaly import BehavioralAnomalyDetector
from aether.security.crypto import fingerprint, x25519, x25519_base
from aether.security.manager import SecurityManager
from aether.security.verification import verify_security_model
from aether.security.zerotrust import Principal, Risk, default_policy

ALICE_PRIVATE = bytes.fromhex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
ALICE_PUBLIC = "8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"
BOB_PRIVATE = bytes.fromhex("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb")
BOB_PUBLIC = "de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f"
SHARED = "4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742"


class CryptoTests(unittest.TestCase):
    def test_x25519_rfc7748_vectors(self):
        self.assertEqual(x25519_base(ALICE_PRIVATE).hex(), ALICE_PUBLIC)
        self.assertEqual(x25519_base(BOB_PRIVATE).hex(), BOB_PUBLIC)
        shared = x25519(ALICE_PRIVATE, bytes.fromhex(BOB_PUBLIC)).hex()
        self.assertEqual(shared, SHARED)
        self.assertEqual(shared, x25519(BOB_PRIVATE, bytes.fromhex(ALICE_PUBLIC)).hex())

    def test_fingerprint_is_stable(self):
        self.assertEqual(fingerprint(bytes.fromhex(ALICE_PUBLIC)), fingerprint(bytes.fromhex(ALICE_PUBLIC)))


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = default_policy()

    def test_read_allowed_write_outside_sandbox_denied(self):
        read = self.policy.authorize("agent:files", "fs.read", "/tmp/report.md", Risk.LOW, "app")
        self.assertTrue(read.allow)
        write = self.policy.authorize("agent:files", "fs.write", "/etc/passwd", Risk.MEDIUM, "app")
        self.assertFalse(write.allow)

    def test_write_inside_sandbox_allowed(self):
        write = self.policy.authorize("agent:files", "fs.write", "/data/sandbox/notes.md", Risk.MEDIUM, "app")
        self.assertTrue(write.allow)

    def test_windows_paths_match_policy(self):
        read = self.policy.authorize("agent:files", "fs.read", r"D:\work\Agentic-OS\report.md", Risk.LOW, "app")
        self.assertTrue(read.allow)
        inside = self.policy.authorize("agent:files", "fs.write", r"D:\work\Agentic-OS\sandbox\notes.md", Risk.MEDIUM, "app")
        self.assertTrue(inside.allow)
        outside = self.policy.authorize("agent:files", "fs.write", r"D:\work\Agentic-OS\secrets.txt", Risk.MEDIUM, "app")
        self.assertFalse(outside.allow)

    def test_high_risk_requires_approval_under_supervision(self):
        supervised = Principal("agent:ops", trust=0.9, autonomy="supervised")
        decision = self.policy.authorize(supervised, "plugin.install", "data-analyst", Risk.HIGH, "service")
        self.assertTrue(decision.allow)
        self.assertTrue(decision.requires_approval)

    def test_autonomous_agent_runs_without_prompt(self):
        autonomous = Principal("agent:ops", trust=0.9, autonomy="autonomous")
        decision = self.policy.authorize(autonomous, "plugin.install", "data-analyst", Risk.HIGH, "service")
        self.assertTrue(decision.allow)
        self.assertFalse(decision.requires_approval)

    def test_unknown_action_is_denied(self):
        decision = self.policy.authorize("agent:files", "kernel.module.load", "/dev/kmem", Risk.HIGH, "kernel")
        self.assertFalse(decision.allow)


class AuditTests(unittest.TestCase):
    def test_chain_verifies_and_detects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.log"
            manager = SecurityManager(path)
            manager.authorize("agent:files", "fs.read", "/tmp/x", Risk.LOW, "app")
            manager.authorize("agent:files", "fs.write", "/etc/passwd", Risk.MEDIUM, "app")
            ok, first_bad = manager.verify_audit()
            self.assertTrue(ok)
            self.assertEqual(first_bad, 0)
            self.assertEqual(manager.audit.count(), 2)

            text = path.read_text(encoding="utf-8")
            path.write_text(text.replace('"deny"', '"allow"', 1), encoding="utf-8")
            reopened = SecurityManager(path)
            ok, _ = reopened.verify_audit()
            self.assertFalse(ok)


class FormalTests(unittest.TestCase):
    def test_security_model_has_no_reachable_violation(self):
        result = verify_security_model()
        self.assertTrue(result.ok)
        self.assertGreater(result.states_explored, 0)


class FederatedAnomalyTests(unittest.TestCase):
    def test_updates_merge_across_devices(self):
        phone = BehavioralAnomalyDetector()
        laptop = BehavioralAnomalyDetector()
        for _ in range(40):
            phone.observe("agent:files", "fs.read", {"latency_ms": 12.0, "steps": 2.0, "confidence": 0.9})
        merged = laptop.federated_aggregate([phone.export_update()])
        self.assertGreaterEqual(merged, 1)
        self.assertGreaterEqual(laptop.summary()["buckets"], 1)


if __name__ == "__main__":
    unittest.main()
