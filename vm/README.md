# Running AETHER in a VM

This directory boots a real QEMU virtual machine, installs AETHER inside it, and
drives the guest from the host. It is the fastest way to see the runtime working
in an isolated, OS-like environment without changing your host system.

## What the demo does

1. Boots Alpine Linux 3.22 (`alpine-virt`, kernel 6.12) with 2 vCPU and 2 GiB RAM.
2. Configures DHCP through QEMU user-mode networking.
3. Mounts this repository read-only over 9p at `/mnt/aether`.
4. Installs Python 3 from the Alpine repository.
5. Writes an AETHER banner to `/etc/motd` and runs `python3 -m aether demo`.
6. Starts `python3 -m aether serve` inside the guest.
7. Calls the guest API from the host through a forwarded port
   (`127.0.0.1:8766` → guest `8765`).
8. Powers the VM off and prints the cleaned guest console.

The guest never sees host credentials. The repository mount is read-only.

## Requirements

- `qemu-system-x86_64`
- Python 3.10+ with `pexpect`
- Network access on first run for the Alpine ISO and the `python3` package

```bash
# Debian/Ubuntu
sudo apt install qemu-system-x86
pip install pexpect
```

KVM is used automatically when `/dev/kvm` exists. Without it the script falls
back to QEMU TCG, which is slower but works in containers.

## Run it

```bash
python vm/run_demo.py
# or
./vm/run-demo.sh
```

Useful flags:

```bash
python vm/run_demo.py --port 8767 --memory 4096 --cpus 4
python vm/run_demo.py --iso /path/to/alpine-virt.iso   # skip the download
python vm/run_demo.py --skip-api                       # console only
```

The ISO and the full console log are cached in `vm/.cache/` (git-ignored).

## Scope and honesty

AETHER 0.9 is a userspace agentic OS runtime: the scheduler, memory, policy
engine, agent orchestrator, kernel channel and HAL all run as processes. This VM
runs that runtime inside a standard Linux kernel; it is not a bootable AETHER
kernel or ISO. A bootable image with AETHER as PID 1 is future work, tracked in
the roadmap.
