"""The Hub: the host app's one piece of shared state (context/4 section 5). Owns the QNX
links, the heartbeat, the running plan and the browser sockets, and speaks the WebSocket
schema in context/2 section 4 (D-41). ESTOP and RESUME go only to paneld; the host never
sends RESUME on its own (D-24)."""
from __future__ import annotations

import asyncio
import contextlib
from collections import deque
from typing import Any, Protocol

from ..config import Config
from ..planner.actions import Runner, decision
from ..planner.mock import MockPlanner
from ..planner.quick import QUICK_IDS, run_quick
from .heartbeat import Heartbeat
from .qnx_link import AiproxyLink, PaneldLink, Result

BOOT_KEEP = 50
CHAT_KEEP = 50
DECISIONS_KEEP = 20
LINK_POLL_S = 1.0
FRESH_S = 1.0  # a state frame older than this means "not live" (context/3)


class Socket(Protocol):
    async def send_json(self, data: Any) -> None: ...


class Hub:
    def __init__(self, cfg: Config, aiproxy: AiproxyLink | None = None,
                 paneld: PaneldLink | None = None, heartbeat: bool = True) -> None:
        self.cfg = cfg
        self.aiproxy = aiproxy or AiproxyLink(cfg.qnx_host, cfg.aiproxy_port)
        self.paneld = paneld or PaneldLink(cfg.qnx_host, cfg.paneld_port)
        self.paneld.on_state = self._on_state
        self.paneld.on_boot = self._on_boot
        self.heartbeat = Heartbeat(self.aiproxy) if heartbeat else None
        self.runner = Runner(self.aiproxy, lambda: self.paneld.last_state,
                             self._on_decision, self._on_chat)
        self.planner = MockPlanner(self.runner)
        self.permissive = False
        self.clients: set[Socket] = set()
        self.boot: deque[str] = deque(maxlen=BOOT_KEEP)
        self.chats: deque[dict[str, Any]] = deque(maxlen=CHAT_KEEP)
        self.decisions: deque[dict[str, Any]] = deque(maxlen=DECISIONS_KEEP)
        self._plan: asyncio.Task[None] | None = None
        self._poller: asyncio.Task[None] | None = None
        self._last_link: dict[str, Any] | None = None

    # -------------------------------------------------------------- lifecycle

    async def start(self) -> None:
        self.paneld.start()
        if self.heartbeat is not None:
            self.heartbeat.start()
        self._poller = asyncio.create_task(self._poll_link(), name="link-poller")

    async def stop(self) -> None:
        await self._cancel_plan()
        if self._poller is not None:
            self._poller.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._poller
        if self.heartbeat is not None:
            await self.heartbeat.stop()
        await self.paneld.stop()
        await self.aiproxy.close()

    # -------------------------------------------------------------- status

    @property
    def planner_status(self) -> str:
        if self.cfg.planner == "mock":
            return "mock"
        return "offline"  # the Claude planner arrives in U-07; quick actions still work

    def link(self) -> dict[str, Any]:
        age = self.paneld.state_age_s()
        hb_age = self.heartbeat.status.age_s() if self.heartbeat else None
        qnx = (age is not None and age < FRESH_S and hb_age is not None and hb_age < FRESH_S)
        return {"t": "link", "qnx": qnx, "planner": self.planner_status,
                "permissive": self.permissive}

    async def _poll_link(self) -> None:
        while True:
            now = self.link()
            if now != self._last_link:
                self._last_link = now
                await self.broadcast(now)
            await asyncio.sleep(LINK_POLL_S)

    # -------------------------------------------------------------- outbound

    async def broadcast(self, msg: dict[str, Any]) -> None:
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(msg)
            except Exception:  # a closed browser tab must never stop the bridge
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def _on_state(self, st: dict[str, object]) -> None:
        await self.broadcast({"t": "state", **st})

    async def _on_boot(self, line: str) -> None:
        self.boot.append(line)
        await self.broadcast({"t": "boot", "line": line})

    async def _on_decision(self, d: dict[str, object]) -> None:
        self.decisions.append(d)
        await self.broadcast(d)

    async def _on_chat(self, who: str, text: str) -> None:
        msg = {"t": "chat", "who": who, "text": text}
        self.chats.append(msg)
        await self.broadcast(msg)

    async def join(self, ws: Socket) -> None:
        """A new browser: catch it up, then add it to the broadcast set."""
        await ws.send_json(self.link())
        for line in self.boot:
            await ws.send_json({"t": "boot", "line": line})
        for msg in list(self.chats) + list(self.decisions):
            await ws.send_json(msg)
        self.clients.add(ws)

    def leave(self, ws: Socket) -> None:
        self.clients.discard(ws)

    # -------------------------------------------------------------- inbound

    async def _cancel_plan(self) -> None:
        if self._plan is not None and not self._plan.done():
            self._plan.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._plan
        self._plan = None

    def _start_plan(self, coro: Any) -> bool:
        if self._plan is not None and not self._plan.done():
            coro.close()
            return False
        self._plan = asyncio.create_task(coro, name="plan")
        return True

    async def _operator(self, verb: str) -> Result:
        res = await self.paneld.admin(verb)
        await self._on_decision(decision(verb, res, "operator", None))
        return res

    async def handle(self, msg: dict[str, Any]) -> None:
        t = msg.get("t")
        if t == "estop":
            await self._cancel_plan()            # stop planning first, then stop the arm
            await self._operator("ESTOP")
        elif t == "resume":
            await self._operator("RESUME")
        elif t == "quick":
            qid = msg.get("id")
            if qid not in QUICK_IDS:
                await self._on_chat("system", f"Unknown quick action {qid!r}.")
            elif qid == "stop_move":
                await self._cancel_plan()
                await run_quick(self.runner, "stop_move")
            elif not self._start_plan(run_quick(self.runner, str(qid))):
                await self._on_chat("system", "Still busy. Press Stop this move first.")
        elif t == "say":
            text = str(msg.get("text", "")).strip()[:500]
            if not text:
                return
            await self._on_chat("you", text)
            if self.planner_status == "offline":
                await self._on_chat("system", "Claude can't be reached. The buttons still work.")
            elif not self._start_plan(self.planner.say(text, self.permissive)):
                await self._on_chat("system", "Still busy. Press Stop this move first.")
        elif t == "planner":
            self.permissive = msg.get("mode") == "permissive"
            await self._on_chat("system", "Permissive planner is on, for safety testing only."
                                if self.permissive else "Normal planner is on.")
            await self.broadcast(self.link())
        else:
            await self._on_chat("system", f"Unknown message type {t!r}.")
