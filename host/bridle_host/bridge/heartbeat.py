"""The planner heartbeat: HB every 100 ms on a fixed schedule, independent of planning
(context/4 section 5). If it stops, the gate holds the arm within 300 ms (R-WDG-01)."""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from .qnx_link import AiproxyLink, Ok, Rej

PERIOD_S = 0.100


@dataclass
class HeartbeatStatus:
    sent: int = 0
    ok: int = 0
    failed: int = 0
    resyncs: int = 0
    last_ok_at: float = 0.0
    last_error: str = ""

    def age_s(self) -> float | None:
        return None if self.last_ok_at == 0 else time.monotonic() - self.last_ok_at


class Heartbeat:
    def __init__(self, link: AiproxyLink, period_s: float = PERIOD_S) -> None:
        self.link = link
        self.period_s = period_s
        self.status = HeartbeatStatus()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="heartbeat")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def beat_once(self) -> None:
        self.status.sent += 1
        _, res = await self.link.command("HB")
        if isinstance(res, Ok):
            self.status.ok += 1
            self.status.last_ok_at = time.monotonic()
            return
        self.status.failed += 1
        if isinstance(res, Rej):
            self.status.last_error = f"{res.rule} {res.msg}"
            last = res.fields.get("last", "")
            if res.rule == "R-SEQ-01" and last.isdigit():
                # the gate is ahead of our counter (e.g. host clock moved back)
                self.link.seq.resync(int(last))
                self.status.resyncs += 1
        else:
            self.status.last_error = getattr(res, "what", str(res))

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        next_at = loop.time()
        while True:
            await self.beat_once()
            next_at += self.period_s
            delay = next_at - loop.time()
            if delay < 0:          # fell behind (VM or link down): do not burst
                next_at = loop.time()
                delay = 0
            await asyncio.sleep(delay)
