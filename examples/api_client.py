"""Run the HTTP API in a thread and drive it with the typed client."""

import threading

from aether.api import AetherClient, create_server
from aether.config import Settings
from aether.runtime.engine import AetherRuntime


def main() -> None:
    runtime = AetherRuntime(settings=Settings()).start()
    server = create_server(runtime, port=0, token="demo-token")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    client = AetherClient(base, token="demo-token")

    try:
        print("health:", client.health()["ok"])
        print("ask:", client.ask("calculate 6*7")["text"])
        print("install:", client.install("research-pack")["ok"])
        print("agents:", [agent["name"] for agent in client.agents()["agents"]])
        print("catalogue:", [item["id"] for item in client.catalogue()["listings"]])
        print("search:", len(client.search("launch")["hits"]), "hits")
    finally:
        server.shutdown()
        server.server_close()
        runtime.stop()


if __name__ == "__main__":
    main()
