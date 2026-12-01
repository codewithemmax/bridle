"""qnx_link against fake aiproxy and paneld servers: parsing, seq order, timeouts."""
from __future__ import annotations

import asyncio
import re

import pytest

from bridle_host.bridge.qnx_link import (SEQ_EPOCH, AiproxyLink, Down, Ok, PaneldLink, Rej,
                                         SeqCounter, Timeout, parse_reply, parse_state)


# ------------------------------------------------------------------ parsing

def test_parse_ok() -> None:
    r = parse_reply("OK seq=42 eta=1500\n")
    assert r == Ok(line="OK seq=42 eta=1500", seq=42, eta_ms=1500)


def test_parse_rej_with_fields_and_spaces_in_msg() -> None:
    r = parse_reply('REJ seq=43 rule=R-JL-02 joint=2 req=-130.0 lim=-120.0 msg="elbow below its limit"')
    assert isinstance(r, Rej)
    assert (r.seq, r.rule, r.msg) == (43, "R-JL-02", "elbow below its limit")
    assert r.fields == {"joint": "2", "req": "-130.0", "lim": "-120.0"}


def test_parse_unexpected_text_is_a_refusal() -> None:
    assert isinstance(parse_reply("garbage"), Rej)


def test_parse_state() -> None:
    st = parse_state("ST tick=12 mode=ARMED j=-90.0,30.0,-60.0,0.0 g=8.0 hb=40 jit=0 jmax=920 "
                     "miss=0 ok=3 rej=1 last=REJ:R-ZONE-02:44 frac=0.50")
    assert st is not None
    assert st["mode"] == "ARMED" and st["j"] == [-90.0, 30.0, -60.0, 0.0]
    assert st["tick"] == 12 and st["frac"] == 0.5 and st["last"] == "REJ:R-ZONE-02:44"
    assert parse_state("BOOT x") is None


# ------------------------------------------------------------------ seq

def test_seq_seeded_from_clock_and_rises() -> None:
    s = SeqCounter(now=SEQ_EPOCH + 1000.0)
    assert s.take() == 100000
    assert s.take() == 100001


def test_seq_restart_lands_above_previous_run() -> None:
    first = SeqCounter(now=SEQ_EPOCH + 1000.0)
    for _ in range(5000):          # 50 s of heavy use at 100 lines per second
        first.take()
    later = SeqCounter(now=SEQ_EPOCH + 1051.0)
    assert later.peek() > first.peek()


def test_seq_resync_only_moves_forward() -> None:
    s = SeqCounter(now=SEQ_EPOCH + 10.0)
    s.resync(5_000_000)
    assert s.take() == 5_000_001
    s.resync(10)
    assert s.take() == 5_000_002


# ------------------------------------------------------------------ fake servers

class FakeGate:
    """Replies OK to every line, or stays silent when mute; records seqs in arrival order."""

    def __init__(self, mute: bool = False) -> None:
        self.mute = mute
        self.seqs: list[int] = []
        self.lines: list[str] = []

    async def handle(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        while raw := await r.readline():
            line = raw.decode().strip()
            self.lines.append(line)
            m = re.search(r"seq=(\d+)", line)
            seq = int(m.group(1)) if m else 0
            self.seqs.append(seq)
            if not self.mute:
                await asyncio.sleep(0.001)
                w.write(f"OK seq={seq} eta=0\n".encode())
                await w.drain()


async def serve(handler) -> tuple[asyncio.AbstractServer, int]:
    srv = await asyncio.start_server(handler, "127.0.0.1", 0)
    return srv, srv.sockets[0].getsockname()[1]


@pytest.mark.asyncio
async def test_concurrent_heartbeat_and_commands_reach_gate_in_seq_order() -> None:
    gate = FakeGate()
    srv, port = await serve(gate.handle)
    link = AiproxyLink("127.0.0.1", port)

    async def heartbeats() -> None:
        for _ in range(30):
            await link.command("HB")

    async def commands() -> None:
        for _ in range(30):
            await link.command("MOVE", "j=-90,30,-60,0 t=2000")

    await asyncio.gather(heartbeats(), commands())
    await link.close()
    srv.close()
    assert len(gate.seqs) == 60
    assert gate.seqs == sorted(gate.seqs) and len(set(gate.seqs)) == 60


@pytest.mark.asyncio
async def test_raw_sends_the_line_unchanged() -> None:
    gate = FakeGate()
    srv, port = await serve(gate.handle)
    link = AiproxyLink("127.0.0.1", port)
    sent, res = await link.raw("DISABLE_LIMITS")
    await link.close()
    srv.close()
    assert sent == "DISABLE_LIMITS" and gate.lines == ["DISABLE_LIMITS"]
    assert isinstance(res, Ok)


@pytest.mark.asyncio
async def test_silent_gate_times_out() -> None:
    srv, port = await serve(FakeGate(mute=True).handle)
    link = AiproxyLink("127.0.0.1", port)
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    _, res = await link.command("HB")
    srv.close()
    assert isinstance(res, Timeout)
    assert 0.9 <= loop.time() - t0 < 2.0


@pytest.mark.asyncio
async def test_nothing_listening_is_down() -> None:
    srv, port = await serve(FakeGate().handle)
    srv.close()
    await srv.wait_closed()
    _, res = await AiproxyLink("127.0.0.1", port).command("HB")
    assert isinstance(res, Down)


@pytest.mark.asyncio
async def test_paneld_states_boot_and_admin() -> None:
    async def handle(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        w.write(b"BOOT armgate: ready (HOLD)\n")
        for i in range(3):
            w.write(f"ST tick={i} mode=HOLD j=-90.0,30.0,-60.0,0.0 frac=1.00\n".encode())
        await w.drain()
        while raw := await r.readline():
            w.write(b"OK seq=0 eta=0\n" if raw.strip() == b"ESTOP" else b"REJ seq=0 rule=x msg=\"no\"\n")
            await w.drain()

    srv, port = await serve(handle)
    states: list[dict] = []
    boots: list[str] = []
    link = PaneldLink("127.0.0.1", port, on_state=states.append, on_boot=boots.append)
    link.start()
    for _ in range(50):
        if len(states) == 3:
            break
        await asyncio.sleep(0.02)
    res = await link.admin("ESTOP")
    refused = await link.admin("MOVE seq=1 j=0,0,0,0 t=1")
    await link.stop()
    srv.close()
    assert boots == ["armgate: ready (HOLD)"]
    assert [s["tick"] for s in states] == [0, 1, 2]
    assert isinstance(res, Ok)
    assert isinstance(refused, Rej) and refused.rule == "R-AUTH-01"
