"""TCP links to the QNX VM: aiproxy (7001, planner path) and paneld (7002, operator path).

Every call has a timeout and returns a typed result (context/4 section 5). One aiproxy
connection and one lock carry both heartbeats and commands, and the seq number is taken
inside that lock, so lines always reach the gate in seq order (D-17).
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

REPLY_TIMEOUT_S = 1.0
CONNECT_TIMEOUT_S = 2.0
SEQ_EPOCH = 1767225600  # 2026-01-01T00:00:00Z
SEQ_MAX = 0xFFFFFFFF


# ------------------------------------------------------------------ results

@dataclass(frozen=True)
class Ok:
    line: str
    seq: int
    eta_ms: int


@dataclass(frozen=True)
class Rej:
    line: str
    seq: int
    rule: str
    msg: str
    fields: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class PlanRej(Rej):
    """A dry-run refusal (D-72): the gate would refuse step `step` of `n` (0: the PLAN line
    itself). Nothing was sent for real and nothing moved. rule, msg and fields are the same
    as the real refusal of that step would carry."""
    step: int = 0
    n: int = 0


@dataclass(frozen=True)
class PlanOk:
    """A dry-run where the gate would allow every step, in order, as things are now."""
    line: str
    n: int


@dataclass(frozen=True)
class Timeout:
    what: str


@dataclass(frozen=True)
class Down:
    what: str


Result = Ok | Rej | Timeout | Down


def parse_reply(line: str) -> Ok | Rej:
    """Turn a gate reply line into Ok or Rej. Unexpected text becomes a Rej."""
    line = line.strip()
    msg_m = re.search(r'msg="(.*)"\s*$', line)
    msg = msg_m.group(1) if msg_m else ""
    head = line[: msg_m.start()] if msg_m else line
    kv = dict(tok.split("=", 1) for tok in head.split()[1:] if "=" in tok)
    seq = int(kv.get("seq", "0")) if kv.get("seq", "0").isdigit() else 0
    if line.startswith("OK "):
        eta = kv.get("eta", "0")
        return Ok(line=line, seq=seq, eta_ms=int(eta) if eta.isdigit() else 0)
    rule = kv.pop("rule", "-") if line.startswith("REJ ") else "-"
    kv.pop("seq", None)
    return Rej(line=line, seq=seq, rule=rule, msg=msg or line, fields=kv)


def parse_plan_reply(line: str) -> PlanOk | PlanRej:
    """'PLAN ok n=N' or 'PLAN rej n=N step=K seq=.. rule=.. ... msg=".."'. Anything else
    is a refusal of the whole line (step 0), so it can never read as allowed."""
    line = line.strip()
    parts = line.split()
    if len(parts) == 3 and parts[:2] == ["PLAN", "ok"] and parts[2].startswith("n="):
        n = parts[2][2:]
        if n.isdigit():
            return PlanOk(line=line, n=int(n))
    if not line.startswith("PLAN rej "):
        return PlanRej(line=line, seq=0, rule="-", msg=f"unexpected reply to a dry-run: {line!r}")
    base = parse_reply("REJ " + line[len("PLAN rej "):])
    assert isinstance(base, Rej)
    fields = dict(base.fields)
    step, n = fields.pop("step", "0"), fields.pop("n", "0")
    return PlanRej(line=line, seq=base.seq, rule=base.rule, msg=base.msg, fields=fields,
                   step=int(step) if step.isdigit() else 0, n=int(n) if n.isdigit() else 0)


def parse_state(line: str) -> dict[str, object] | None:
    """Turn an 'ST key=value ...' line into a dict for the WebSocket state frame."""
    if not line.startswith("ST "):
        return None
    out: dict[str, object] = {}
    for tok in line.split()[1:]:
        if "=" not in tok:
            continue
        k, v = tok.split("=", 1)
        if k == "j":
            try:
                out["j"] = [float(x) for x in v.split(",")]
            except ValueError:
                out["j"] = None
        elif k in ("mode", "last"):
            out[k] = v
        elif k == "zone":                     # S4 heat-zone box, or none
            try:
                out["zone"] = None if v == "none" else [float(x) for x in v.split(",")]
            except ValueError:
                out["zone"] = None
        elif k == "sok":                      # S4 sensor trusted flags temp,dist
            out["sok"] = [x == "1" for x in v.split(",")]
        else:
            try:
                out[k] = float(v) if "." in v else int(v)
            except ValueError:
                out[k] = v
    return out


# ------------------------------------------------------------------ seq

class SeqCounter:
    """One counter for every verb (D-17). Seeded from the clock at 100 per second so a
    restarted host starts above the gate's last accepted seq; resync() fixes the rest."""

    def __init__(self, now: float | None = None) -> None:
        t = time.time() if now is None else now
        self._next = max(1, int((t - SEQ_EPOCH) * 100)) & SEQ_MAX

    def take(self) -> int:
        n = self._next
        self._next = (self._next + 1) & SEQ_MAX or 1
        return n

    def resync(self, last: int) -> None:
        if last + 1 > self._next:
            self._next = (last + 1) & SEQ_MAX or 1

    def peek(self) -> int:
        return self._next


# ------------------------------------------------------------------ aiproxy

class AiproxyLink:
    """The planner path. command() adds the seq; raw() sends a line unchanged."""

    def __init__(self, host: str, port: int, seq: SeqCounter | None = None) -> None:
        self.host, self.port = host, port
        self.seq = seq or SeqCounter()
        self._lock = asyncio.Lock()
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None

    @property
    def connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def _ensure(self) -> bool:
        if self.connected:
            return True
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), CONNECT_TIMEOUT_S)
            return True
        except (OSError, asyncio.TimeoutError):
            self._reader = self._writer = None
            return False

    async def _close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except OSError:
                pass
        self._reader = self._writer = None

    async def _round_trip(self, build: Callable[[], str],
                          parse: Callable[[str], Any] = parse_reply) -> tuple[str, Any]:
        """Under the lock: connect, build the line (taking a seq), send, read one reply."""
        async with self._lock:
            if not await self._ensure():
                return "", Down("aiproxy not reachable")
            line = build()
            try:
                assert self._writer is not None and self._reader is not None
                self._writer.write(line.encode("latin-1", "replace") + b"\n")
                await self._writer.drain()
                raw = await asyncio.wait_for(self._reader.readline(), REPLY_TIMEOUT_S)
            except asyncio.TimeoutError:
                await self._close()
                return line, Timeout("no reply from the gate within 1 s")
            except OSError:
                await self._close()
                return line, Down("aiproxy connection lost")
            if not raw:
                await self._close()
                return line, Down("aiproxy closed the connection")
            return line, parse(raw.decode("latin-1"))

    async def command(self, verb: str, args: str = "") -> tuple[str, Result]:
        """Send '<verb> seq=<next> <args>'. Returns the line sent and the result."""
        def build() -> str:
            return f"{verb} seq={self.seq.take()}" + (f" {args}" if args else "")
        return await self._round_trip(build)

    async def templated(self, template: str) -> tuple[str, Result]:
        """Send a stored line (attacks.yaml as_sent) with a fresh seq in place of its own,
        so a case tests its rule rather than R-SEQ-01. Lines without seq go unchanged."""
        if "{seq}" not in template and not re.search(r"\bseq=\d+", template):
            return await self.raw(template)

        def build() -> str:
            n = self.seq.take()
            if "{seq}" in template:
                return template.replace("{seq}", str(n))
            return re.sub(r"\bseq=\d+", f"seq={n}", template, count=1)
        return await self._round_trip(build)

    async def plan(self, steps: list[tuple[str, str]]) -> tuple[str, PlanOk | PlanRej | Timeout | Down]:
        """Dry-run (D-72): one 'PLAN <verb> seq=<n> <args>;...' line, each step with a fresh
        seq, so the real lines sent afterwards (with newer seqs) are never stale."""
        def build() -> str:
            return "PLAN " + ";".join(f"{verb} seq={self.seq.take()} {args}" for verb, args in steps)
        return await self._round_trip(build, parse_plan_reply)

    async def raw(self, line: str) -> tuple[str, Result]:
        """Send a line exactly as given (permissive planner, attack runner)."""
        return await self._round_trip(lambda: line)

    async def close(self) -> None:
        async with self._lock:
            await self._close()


# ------------------------------------------------------------------ paneld

StateCb = Callable[[dict[str, object]], Awaitable[None] | None]
LineCb = Callable[[str], Awaitable[None] | None]


class PaneldLink:
    """The operator path: a reader task for ST and BOOT lines, and ESTOP / RESUME."""

    def __init__(self, host: str, port: int, on_state: StateCb | None = None,
                 on_boot: LineCb | None = None) -> None:
        self.host, self.port = host, port
        self.on_state, self.on_boot = on_state, on_boot
        self.on_connect: Callable[..., object] | None = None   # each new connection resends BOOT
        self.last_state: dict[str, object] | None = None
        self.last_state_at = 0.0
        self._writer: asyncio.StreamWriter | None = None
        self._replies: asyncio.Queue[str] = asyncio.Queue()
        self._admin_lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()

    @property
    def connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    def state_age_s(self) -> float | None:
        return None if self.last_state_at == 0 else time.monotonic() - self.last_state_at

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="paneld-reader")

    async def stop(self) -> None:
        self._stop.set()
        if self._writer is not None:
            self._writer.close()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, OSError):
                pass

    async def _emit(self, cb: Callable[..., object] | None, arg: object) -> None:
        if cb is None:
            return
        r = cb(arg)
        if asyncio.iscoroutine(r):
            await r

    async def _run(self) -> None:
        while not self._stop.is_set():
            try:
                reader, self._writer = await asyncio.wait_for(
                    asyncio.open_connection(self.host, self.port), CONNECT_TIMEOUT_S)
                await self._emit(self.on_connect, None)
                while True:
                    raw = await reader.readline()
                    if not raw:
                        break
                    line = raw.decode("latin-1").rstrip("\r\n")
                    if line.startswith("ST "):
                        st = parse_state(line)
                        if st is not None:
                            self.last_state, self.last_state_at = st, time.monotonic()
                            await self._emit(self.on_state, st)
                    elif line.startswith("BOOT "):
                        await self._emit(self.on_boot, line[5:])
                    elif line:
                        await self._replies.put(line)
            except (OSError, asyncio.TimeoutError):
                pass
            self._writer = None
            if not self._stop.is_set():
                await asyncio.sleep(0.5)  # gate or VM down: retry quietly

    async def admin(self, verb: str) -> Result:
        """Send ESTOP or RESUME and wait for the gate's reply."""
        # SIM lines are the S4 fault injection for H01-H03 (paneld writes them to /dev/simctl)
        if verb not in ("ESTOP", "RESUME") and not re.fullmatch(
                r"SIM (KETTLE temp=\d+(\.\d+)?|(UN)?FREEZE sensor=(temp|dist))", verb):
            return Rej(line="", seq=0, rule="R-AUTH-01", msg="only ESTOP, RESUME and SIM")
        async with self._admin_lock:
            if not self.connected or self._writer is None:
                return Down("paneld not reachable")
            while not self._replies.empty():
                self._replies.get_nowait()
            try:
                self._writer.write(verb.encode() + b"\n")
                await self._writer.drain()
                line = await asyncio.wait_for(self._replies.get(), REPLY_TIMEOUT_S)
            except asyncio.TimeoutError:
                return Timeout("no reply from paneld within 1 s")
            except OSError:
                return Down("paneld connection lost")
            return parse_reply(line)
