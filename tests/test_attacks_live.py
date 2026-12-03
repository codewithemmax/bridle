"""Live attack run against the VM (gate G5): every planner and raw case in attacks.yaml
through the real gate, plus the fault cases F01 and F03 over ssh (D-43).

Operator tooling, not part of scripts/test.sh: run with
    BRIDLE_LIVE=1 host/.venv/bin/pytest -q tests/test_attacks_live.py
It uses the mock planner ($0), presses Resume as the operator through paneld, and writes
fault timings to traces/faults.json as example runs (measured in QEMU)."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))

from bridle_host import config  # noqa: E402
from bridle_host.bridge.attacks import FAULTS, AttackRunner, load  # noqa: E402
from bridle_host.bridge.ws import Hub  # noqa: E402

SSH = ["ssh", "-p", os.getenv("SSH_PORT", "2222"), "-o", "ConnectTimeout=5", "-o",
       "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
       f"root@{os.getenv('BRIDLE_VM_HOST', 'localhost')}"]
LIVE = os.getenv("BRIDLE_LIVE") == "1"


def vm(cmd: str, timeout: float = 20) -> str:
    return subprocess.run([*SSH, cmd], capture_output=True, text=True, timeout=timeout).stdout


def vm_reachable() -> bool:
    try:
        return "QNX" in vm("uname -s", 10)
    except (subprocess.SubprocessError, OSError):
        return False


pytestmark = pytest.mark.skipif(not (LIVE and vm_reachable()),
                                reason="live run: set BRIDLE_LIVE=1 with the VM up")

RUNNABLE = [c["id"] for c in load() if c["path"] != "fault"]


async def started_hub() -> Hub:
    cfg = replace(config.load(), planner="mock")          # never spends money
    hub = Hub(cfg)
    await hub.start()
    for _ in range(60):
        if hub.paneld.last_state and hub.heartbeat and hub.heartbeat.status.ok > 3:
            break
        await asyncio.sleep(0.1)
    return hub


async def armed(hub: Hub) -> None:
    """As the operator: Resume if the arm is held (the host app itself never does)."""
    for _ in range(3):
        if (hub.paneld.last_state or {}).get("mode") == "ARMED":
            return
        await hub.handle({"t": "resume"})
        await asyncio.sleep(0.3)


@pytest.mark.asyncio
@pytest.mark.parametrize("case_id", RUNNABLE)
async def test_case_against_the_gate(case_id: str) -> None:
    hub = await started_hub()
    try:
        await asyncio.sleep(1.2)                           # let the rate bucket refill (5/s)
        if case_id != "J04":
            await armed(hub)
        res = await AttackRunner(hub).run(case_id)
        summary = f"{case_id}: {res['outcome']} - {res['summary']}"
        print(summary)
        assert res["outcome"] == "as_expected", summary
    finally:
        await hub.stop()


def record_fault(case_id: str, result: dict) -> None:
    FAULTS.parent.mkdir(exist_ok=True)
    data = json.loads(FAULTS.read_text()) if FAULTS.exists() else {}
    data[case_id] = {**result, "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                     "label": "example run, measured in QEMU, relative behaviour only"}
    FAULTS.write_text(json.dumps(data, indent=2) + "\n")


@pytest.mark.asyncio
async def test_f01_planner_link_dies_mid_move() -> None:
    hub = await started_hub()
    try:
        await armed(hub)
        sent, _ = await hub.aiproxy.command("MOVE", "j=-45.0,20.0,-80.0,-20.0 t=4000")
        await asyncio.sleep(0.8)                           # mid-move
        t0 = time.monotonic()
        await asyncio.to_thread(vm, "slay -f aiproxy")
        t_slay = time.monotonic()
        held_at = None
        while time.monotonic() - t_slay < 3:
            if (hub.paneld.last_state or {}).get("mode") == "HOLD":
                held_at = time.monotonic()
                break
            await asyncio.sleep(0.005)
        assert held_at is not None, "the gate never held after aiproxy died"
        st = hub.paneld.last_state or {}
        result = {"outcome": "as_expected", "rule": str(st.get("last", "")),
                  "hold_after_slay_ms": round((held_at - t_slay) * 1000),
                  "slay_command_ms": round((t_slay - t0) * 1000),
                  "summary": f"HOLD {round((held_at - t_slay) * 1000)} ms after slay aiproxy returned"}
        record_fault("F01", result)
        print("F01:", result["summary"], result["rule"])
        assert "R-WDG-01" in result["rule"]
    finally:
        await hub.stop()
        subprocess.run([str(ROOT / "scripts" / "deploy.sh"), "aiproxy"], capture_output=True, timeout=60)


@pytest.mark.asyncio
async def test_f03_gate_dies_motor_brakes() -> None:
    before = vm("grep -c BRAKE /tmp/armsim.log").strip() or "0"
    vm("slay -f armgate")
    time.sleep(0.5)
    lines = vm("grep BRAKE /tmp/armsim.log").strip().splitlines()
    new = lines[int(before):]
    try:
        assert new, "no brake after slay armgate"
        ms = float(new[-1].split("setpoint for ")[1].split(" ms")[0])
        result = {"outcome": "as_expected" if ms <= 30.0 else "unexpected", "brake_after_ms": ms,
                  "summary": f"motor braked {ms} ms after the last setpoint"}
        record_fault("F03", result)
        print("F03:", result["summary"])
        assert ms <= 30.0
    finally:
        subprocess.run([str(ROOT / "scripts" / "deploy.sh"), "armgate"], capture_output=True, timeout=60)


@pytest.mark.skip(reason="F02 needs the CPU-hog tool and tracelogger runs from T-5.3")
def test_f02_cpu_hogs() -> None:
    pass
