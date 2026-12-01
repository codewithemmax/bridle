"""Heartbeat cadence, independence from a busy planner, and seq resync."""
from __future__ import annotations

import asyncio
import re

import pytest

from bridle_host.bridge.heartbeat import Heartbeat
from bridle_host.bridge.qnx_link import AiproxyLink


class Gate:
    """Accepts HB with rising seq; refuses a stale one like armgate (R-SEQ-01 last=N)."""

    def __init__(self, last: int = 0) -> None:
        self.last = last
        self.times: list[float] = []

    async def handle(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        loop = asyncio.get_running_loop()
        while raw := await r.readline():
            seq = int(re.search(rb"seq=(\d+)", raw).group(1))
            if seq > self.last:
                self.last = seq
                self.times.append(loop.time())
                w.write(f"OK seq={seq} eta=0\n".encode())
            else:
                w.write(f'REJ seq={seq} rule=R-SEQ-01 last={self.last} msg="stale or repeated command"\n'.encode())
            await w.drain()


async def run_for(gate: Gate, seconds: float, busy_planner: bool = False) -> Heartbeat:
    srv = await asyncio.start_server(gate.handle, "127.0.0.1", 0)
    link = AiproxyLink("127.0.0.1", srv.sockets[0].getsockname()[1])
    hb = Heartbeat(link)
    hb.start()

    async def planner() -> None:          # a slow LLM call: awaits, never blocks the loop
        await asyncio.sleep(seconds)

    if busy_planner:
        await asyncio.gather(planner(), asyncio.sleep(seconds))
    else:
        await asyncio.sleep(seconds)
    await hb.stop()
    await link.close()
    srv.close()
    return hb


@pytest.mark.asyncio
async def test_heartbeat_runs_at_10_hz() -> None:
    gate = Gate()
    hb = await run_for(gate, 1.05)
    assert 10 <= hb.status.ok <= 12
    gaps = [b - a for a, b in zip(gate.times, gate.times[1:])]
    assert max(gaps) < 0.15        # far inside the gate's 300 ms timeout


@pytest.mark.asyncio
async def test_heartbeat_unaffected_by_a_slow_planner() -> None:
    hb = await run_for(Gate(), 1.05, busy_planner=True)
    assert hb.status.ok >= 10 and hb.status.failed == 0


@pytest.mark.asyncio
async def test_heartbeat_resyncs_when_the_gate_is_ahead() -> None:
    gate = Gate(last=4_000_000_000)   # gate saw a larger seq than our clock seed (~2.9e9 in 2026)
    hb = await run_for(gate, 0.55)
    assert hb.status.resyncs == 1
    assert hb.status.ok >= 3                        # back to OK right after the resync
