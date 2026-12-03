import json
import threading
import unittest
import urllib.request

from aether.api import AetherClient, create_server

from tests.helpers import runtime


class APITests(unittest.TestCase):
    def _serve(self, rt, token=None):
        server = create_server(rt, port=0, token=token)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return server, f"http://127.0.0.1:{server.server_address[1]}"

    def test_health_is_public_and_status_needs_token(self):
        with runtime() as rt:
            _, base = self._serve(rt, token="secret")
            self.assertTrue(AetherClient(base).health()["ok"])
            with self.assertRaises(RuntimeError):
                AetherClient(base).status()
            self.assertIn("version", AetherClient(base, token="secret").status())

    def test_ask_and_memory_search(self):
        with runtime() as rt:
            _, base = self._serve(rt)
            client = AetherClient(base)
            result = client.ask("calculate 9*9")
            self.assertTrue(result["ok"])
            self.assertIn("81", result["text"])
            client.ask("remember that the release codename is helios")
            hits = client.search("codename")["hits"]
            self.assertTrue(hits)

    def test_install_over_http(self):
        with runtime() as rt:
            _, base = self._serve(rt)
            client = AetherClient(base)
            self.assertTrue(client.install("research-pack")["ok"])
            names = [agent["name"] for agent in client.agents()["agents"]]
            self.assertIn("research_pack", names)

    def test_console_is_served(self):
        with runtime() as rt:
            _, base = self._serve(rt)
            with urllib.request.urlopen(base + "/", timeout=5) as response:
                body = response.read().decode()
            self.assertIn("AETHER", body)
            self.assertIn("Agentic OS", body)

    def test_unknown_route_returns_404(self):
        with runtime() as rt:
            _, base = self._serve(rt)
            with self.assertRaises(Exception):
                AetherClient(base)._request("GET", "/api/nope")

    def test_openapi_document(self):
        with runtime() as rt:
            _, base = self._serve(rt)
            spec = AetherClient(base)._request("GET", "/api/openapi.json")
            self.assertIn("/api/ask", spec["paths"])


if __name__ == "__main__":
    unittest.main()
