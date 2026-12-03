#!/usr/bin/env python3
"""Boot AETHER inside a QEMU Alpine Linux VM and exercise it end to end.

The guest mounts this repository read-only over 9p, installs Python 3 from the
Alpine repository, runs ``python3 -m aether demo``, starts ``aether serve`` and
the host calls the guest API through a forwarded port.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import sys
import time
import urllib.request

REPO = pathlib.Path(__file__).resolve().parent.parent
CACHE = REPO / "vm" / ".cache"
DEFAULT_ISO = CACHE / "alpine-virt-3.22.8-x86_64.iso"
ISO_URL = "https://dl-cdn.alpinelinux.org/alpine/v3.22/releases/x86_64/alpine-virt-3.22.8-x86_64.iso"
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def ensure_iso(path: pathlib.Path) -> pathlib.Path:
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"[vm] downloading {ISO_URL}", file=sys.stderr)
    urllib.request.urlretrieve(ISO_URL, path)
    return path


def clean(text: str) -> str:
    text = ANSI.sub("", text.replace("\r", ""))
    return "\n".join(line for line in text.splitlines() if line.strip())


def host_api(port: int) -> dict:
    result: dict = {}
    for _ in range(10):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=10) as response:
                result["health"] = json.load(response)
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/ask",
                data=json.dumps({"text": "calculate 18*24+96"}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                result["ask"] = json.load(response)
            return result
        except Exception as exc:  # guest may still be starting
            result["error"] = f"{type(exc).__name__}: {exc}"
            time.sleep(3)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", type=pathlib.Path, default=DEFAULT_ISO)
    parser.add_argument("--port", type=int, default=8766, help="host port forwarded to guest 8765")
    parser.add_argument("--memory", default="2048", help="guest RAM in MiB")
    parser.add_argument("--cpus", default="2")
    parser.add_argument("--skip-api", action="store_true")
    args = parser.parse_args()

    qemu = shutil.which("qemu-system-x86_64")
    if not qemu:
        print("qemu-system-x86_64 is required (apt install qemu-system-x86)", file=sys.stderr)
        return 2
    try:
        import pexpect
    except ImportError:
        print("pexpect is required (pip install pexpect)", file=sys.stderr)
        return 2

    iso = ensure_iso(args.iso)
    log_path = CACHE / "vm-demo.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("w", encoding="utf-8")

    accel = "kvm" if pathlib.Path("/dev/kvm").exists() else "tcg,thread=multi"
    command = [
        qemu, "-m", args.memory, "-smp", args.cpus, "-accel", accel,
        "-nographic", "-no-reboot", "-cdrom", str(iso),
        "-netdev", f"user,id=n0,hostfwd=tcp:127.0.0.1:{args.port}-:8765",
        "-device", "virtio-net-pci,netdev=n0",
        "-virtfs", f"local,path={REPO},mount_tag=host0,security_model=none,readonly=on",
    ]
    print(f"[vm] accel={accel} port={args.port} repo={REPO}", file=sys.stderr)
    child = pexpect.spawn(command[0], command[1:], timeout=240, encoding="utf-8", codec_errors="replace")
    child.logfile = log
    status = 0

    def run(step: str, marker: str, timeout: int = 120) -> str:
        print(f"[vm] {step}", file=sys.stderr)
        child.sendline(step)
        child.expect(marker, timeout=timeout)
        child.expect(r"# ", timeout=30)
        return marker

    try:
        child.expect("login:", timeout=300)
        child.sendline("root")
        child.expect(r"# ", timeout=60)

        run("ip link set eth0 up; udhcpc -i eth0 -q -n; echo NET_OK", "NET_OK", 90)
        run(
            "mkdir -p /mnt/aether; mount -t 9p -o trans=virtio,version=9p2000.L,ro host0 /mnt/aether; echo MOUNT_OK",
            "MOUNT_OK",
            60,
        )
        run(
            "echo https://dl-cdn.alpinelinux.org/alpine/v3.22/main >> /etc/apk/repositories; "
            "apk update >/dev/null 2>&1; apk add --no-cache python3 >/tmp/apk.log 2>&1; "
            "echo APK_EXIT:$?; python3 --version",
            "APK_EXIT:0",
            300,
        )
        child.sendline(
            "printf '  AETHER OS 0.9 \"Helios\"\\n"
            "  Agentic Execution & Heterogeneous Environment Runtime\\n"
            "  guest: Alpine Linux 3.22 x86_64 | kernel 6.12-virt | QEMU\\n' > /etc/motd; cat /etc/motd"
        )
        child.expect(r"# ", timeout=30)

        run(
            "export PYTHONDONTWRITEBYTECODE=1; cd /mnt/aether; python3 -m aether demo; echo DEMO_EXIT:$?",
            "DEMO_EXIT:0",
            300,
        )
        run(
            "cd /mnt/aether; nohup python3 -m aether serve --host 0.0.0.0 --port 8765 "
            ">/tmp/serve.log 2>&1 & echo SERVE_OK",
            "SERVE_OK",
            30,
        )
        time.sleep(10)

        if not args.skip_api:
            print("[vm] calling guest API from the host", file=sys.stderr)
            result = host_api(args.port)
            print("\n[host] guest API over forwarded port %d:" % args.port)
            print(json.dumps({
                "health_ok": result.get("health", {}).get("ok"),
                "components": list(result.get("health", {}).get("components", {})),
                "ask_ok": result.get("ask", {}).get("ok"),
                "ask_text": result.get("ask", {}).get("text"),
                "ask_intent": result.get("ask", {}).get("intent"),
                "ask_latency_ms": result.get("ask", {}).get("latency_ms"),
                "error": result.get("error"),
            }, indent=2))
            if not result.get("ask", {}).get("ok"):
                status = 1
                child.sendline("cat /tmp/serve.log")
                child.expect(r"# ", timeout=30)

        child.sendline("poweroff -f")
        time.sleep(3)
    except Exception as exc:
        print(f"[vm] failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        status = 1
    finally:
        try:
            child.sendcontrol("a")
            child.send("x")
        except Exception:
            pass
        child.close(force=True)
        log.close()

    text = clean(log_path.read_text(encoding="utf-8", errors="replace"))
    start = text.find("Welcome to Alpine Linux")
    end = text.find("DEMO_EXIT:0")
    print("\n=== guest console ===")
    if start >= 0:
        print(text[start : end + len("DEMO_EXIT:0") if end >= 0 else None])
    else:
        print(text[-4000:])
    print(f"\n[vm] full log: {log_path}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
