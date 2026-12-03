import unittest

from aether.hal import AccelType, HALManager, WorkloadProfile, choose, detect_devices


class DeviceDetectionTests(unittest.TestCase):
    def setUp(self):
        self.devices = detect_devices(
            {"AETHER_GPU": "1", "AETHER_NPU": "1", "AETHER_NEUROMORPHIC": "1", "TPU_NAME": "test"}
        )

    def test_heterogeneous_devices_are_discovered(self):
        kinds = {device.kind for device in self.devices}
        self.assertIn(AccelType.CPU, kinds)
        self.assertIn(AccelType.GPU, kinds)
        self.assertIn(AccelType.NPU, kinds)
        self.assertIn(AccelType.TPU, kinds)
        self.assertIn(AccelType.NEUROMORPHIC, kinds)

    def test_placement_responds_to_power_mode(self):
        workload = WorkloadProfile("inference", flops=1e9, latency_sla_ms=60.0, energy_budget_j=2.0)
        eco = HALManager(power_mode="eco", devices=self.devices).plan(workload)
        performance = HALManager(power_mode="performance", devices=self.devices).plan(workload)
        self.assertIsNotNone(eco)
        self.assertIsNotNone(performance)
        self.assertLessEqual(eco["energy_j"], performance["energy_j"])

    def test_sparse_workload_routes_to_neuromorphic(self):
        workload = WorkloadProfile("event-stream", flops=1e6, sparse=True)
        placement = HALManager(power_mode="balanced", devices=self.devices).plan(workload)
        self.assertEqual(placement["kind"], "neuromorphic")

    def test_deterministic_precision_respects_budget(self):
        gpu = next(device for device in self.devices if device.kind is AccelType.GPU)
        choice = choose(gpu, max_accuracy_loss=0.01, require_deterministic=True)
        self.assertIn(choice.precision, {"fp32", "bf16", "int8"})
        self.assertLessEqual(choice.accuracy_risk, 0.01)

    def test_low_precision_selected_when_budget_allows(self):
        gpu = next(device for device in self.devices if device.kind is AccelType.GPU)
        choice = choose(gpu, max_accuracy_loss=0.06)
        self.assertEqual(choice.precision, "int4")
        self.assertGreater(choice.speedup, 1.0)

    def test_sla_is_reported(self):
        workload = WorkloadProfile("tiny", flops=1e6, latency_sla_ms=1000.0)
        placement = HALManager(power_mode="balanced", devices=self.devices).plan(workload)
        self.assertTrue(placement["meets_sla"])


if __name__ == "__main__":
    unittest.main()
