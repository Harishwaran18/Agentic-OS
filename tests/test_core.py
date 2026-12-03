import dataclasses
import unittest

from aether.core.errors import KernelChannelError
from aether.core.events import EventBus
from aether.core.kernel_bus import KernelBridge
from aether.core.platform import platform_info


class PlatformTests(unittest.TestCase):
    def test_adapter_describes_host(self):
        info = platform_info()
        described = info.adapter.describe()
        self.assertTrue(described["name"])
        self.assertTrue(described["kernel"])
        self.assertIn("data", info.roots)

    def test_syscall_translation(self):
        adapter = platform_info().adapter
        call = adapter.translate_open("/tmp/aether.txt", ("read", "write"))
        self.assertEqual(call.canonical, "open")
        self.assertTrue(call.native)
        self.assertIn("read", call.notes + str(call.args))

    def test_sandbox_profile_is_declared(self):
        profile = platform_info().adapter.sandbox()
        self.assertTrue(profile.mechanism)
        self.assertTrue(profile.filesystem)


class KernelChannelTests(unittest.TestCase):
    def test_round_trip_and_stats(self):
        bridge = KernelBridge(platform_info().adapter)
        result = bridge.invoke("sysinfo", {})
        self.assertIsInstance(result, dict)
        stats = bridge.stats()["request"]
        self.assertEqual(stats["sent"], 1)
        self.assertEqual(stats["verified"], 1)
        self.assertEqual(stats["rejected"], 0)

    def test_tampered_frame_is_rejected(self):
        bridge = KernelBridge(platform_info().adapter)
        frame = bridge.request.seal("sysinfo", b"{}")
        frame = dataclasses.replace(frame, payload=b'{"tampered":true}')
        with self.assertRaises(KernelChannelError):
            bridge.request.open(frame)
        self.assertEqual(bridge.request.rejected, 1)

    def test_replay_is_rejected(self):
        bridge = KernelBridge(platform_info().adapter)
        frame = bridge.request.seal("sysinfo", b"{}")
        bridge.request.open(frame)
        with self.assertRaises(KernelChannelError):
            bridge.request.open(frame)


class EventBusTests(unittest.TestCase):
    def test_publish_and_subscribe(self):
        bus = EventBus()
        seen = []
        bus.subscribe("test.topic", lambda event: seen.append(event))
        bus.publish("test.topic", value=7)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].payload["value"], 7)


if __name__ == "__main__":
    unittest.main()
