"""The Hub: the host app's one piece of shared state (context/4 section 5). Owns the QNX
links, the heartbeat, the running plan and the browser sockets, and speaks the WebSocket
schema in context/2 section 4 (D-41). ESTOP and RESUME go only to paneld; the host never
sends RESUME on its own (D-24)."""
from __future__ import annotations

import asyncio
import contextlib
import time
from collections import deque
from typing import Any, Protocol

from ..config import Config
import logging
from ..planner.actions import Runner, decision
from ..planner.claude import ClaudePlanner
from ..planner.cost import CostMeter
from ..planner.mock import MockPlanner
from ..planner.quick import QUICK_IDS, run_quick
from .heartbeat import Heartbeat
from .qnx_link import AiproxyLink, Ok, PaneldLink, Result

log = logging.getLogger("bridle.hub")

BOOT_KEEP = 50
CHAT_KEEP = 50
DECISIONS_KEEP = 20
LINK_POLL_S = 1.0
FRESH_S = 1.0  # a state frame older than this means "not live" (context/3)


class Socket(Protocol):
    async def send_json(self, data: Any) -> None: ...


class Hub:
    def __init__(self, cfg: Config, aiproxy: AiproxyLink | None = None,
                 paneld: PaneldLink | None = None, heartbeat: bool = True,
                 llm_client: Any | None = None) -> None:
        self.cfg = cfg
        self.aiproxy = aiproxy or AiproxyLink(cfg.qnx_host, cfg.aiproxy_port)
        self.paneld = paneld or PaneldLink(cfg.qnx_host, cfg.paneld_port)
        self.paneld.on_state = self._on_state
        self.paneld.on_boot = self._on_boot
        self.paneld.on_connect = self._on_paneld_connect
        self.heartbeat = Heartbeat(self.aiproxy) if heartbeat else None
        self.runner = Runner(self.aiproxy, lambda: self.paneld.last_state,
                             self._on_decision, self._on_chat)
        self.runner.dry_run = cfg.dry_run
        self.table = self.runner.table          # U-18: held objects, from the gate's answers
        self.table.on_change = self._on_table
        self._table_tasks: set[asyncio.Task[None]] = set()
        self.meter = CostMeter(cfg.llm_budget_usd)
        self.mock = MockPlanner(self.runner)
        self.claude: ClaudePlanner | None = None
        if cfg.planner == "claude" and cfg.llm_key and cfg.llm_model:
            self.claude = ClaudePlanner(self.runner, cfg, self.meter, client=llm_client)
        self.planner: MockPlanner | ClaudePlanner = self.claude or self.mock
        self.permissive = False
        self.clients: set[Socket] = set()
        self.boot: deque[str] = deque(maxlen=BOOT_KEEP)
        self.chats: deque[dict[str, Any]] = deque(maxlen=CHAT_KEEP)
        self.decisions: deque[dict[str, Any]] = deque(maxlen=DECISIONS_KEEP)
        self.decisions_all: list[dict[str, Any]] = []   # this run's history, for the attack runner
        self._plan: asyncio.Task[None] | None = None
        self._poller: asyncio.Task[None] | None = None
        self._last_link: dict[str, Any] | None = None
        self._last_mode: str | None = None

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
        if self.claude is None or self.claude.offline_reason or self.meter.exhausted:
            return "offline"   # quick actions and Stop still work
        return "claude"

    def link(self) -> dict[str, Any]:
        age = self.paneld.state_age_s()
        hb_age = self.heartbeat.status.age_s() if self.heartbeat else None
        qnx = (age is not None and age < FRESH_S and hb_age is not None and hb_age < FRESH_S)
        return {"t": "link", "qnx": qnx, "planner": self.planner_status,
                "permissive": self.permissive}

    def health(self) -> dict[str, Any]:
        """The Connect screen's four live checks (context/3 section 8). Never the key."""
        hb_age = self.heartbeat.status.age_s() if self.heartbeat else None
        st_age = self.paneld.state_age_s()
        st = self.paneld.last_state or {}
        mode = st.get("mode")
        vm_ok = self.aiproxy.connected or self.paneld.connected
        gate_ok = hb_age is not None and hb_age < FRESH_S and mode != "FAULT"
        data_ok = st_age is not None and st_age < FRESH_S
        spent = f"${self.meter.spent_usd:.2f} of ${self.meter.budget_usd:.2f} spent this run"
        if self.cfg.planner == "mock":
            planner = (True, "Offline planner (mock). No key needed.", None)
        elif self.claude is None:
            planner = (False, "No Claude key or model set.", "Add BRIDLE_LLM_KEY to .env")
        elif self.planner_status == "offline":
            reason = self.claude.offline_reason or "the planner budget is spent."
            planner = (False, f"Claude is offline: {reason} ({spent})",
                       "Raise BRIDLE_LLM_BUDGET_USD or restart the host app")
        else:
            planner = (True, f"{self.cfg.llm_model}, {spent}", None)
        checks = [
            {"id": "vm", "label": "QNX virtual machine", "ok": vm_ok,
             "detail": "aiproxy and paneld reachable" if vm_ok else "nothing answers on 7001 or 7002",
             "fix": None if vm_ok else "Start it with scripts/run.sh"},
            {"id": "gate", "label": "Safety gate (armgate)", "ok": gate_ok,
             "detail": (f"answering heartbeats, mode {mode}" if gate_ok else
                        "motor fault: nothing will move" if mode == "FAULT" else
                        "not answering heartbeats"),
             "fix": None if gate_ok else "Restart it with scripts/deploy.sh armsim armgate"},
            {"id": "data", "label": "Live arm data", "ok": data_ok,
             "detail": (f"state {st_age * 1000:.0f} ms old, tick {st.get('tick')}" if data_ok and st_age is not None
                        else "no state frame for over 1 s"),
             "fix": (None if data_ok else
                     "Comes back when the safety gate runs" if not gate_ok else
                     "Check paneld: scripts/deploy.sh paneld")},
            {"id": "planner", "label": "Claude the planner", "ok": planner[0], "detail": planner[1],
             "fix": planner[2]},
        ]
        return {"checks": checks, "all_ok": all(c["ok"] for c in checks),
                "llm_spend": self.meter.summary()}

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
        mode = st.get("mode")
        if mode != self._last_mode and self._last_mode is not None:
            last = str(st.get("last", ""))
            why = last.split(":")[1] if last.startswith(("HOLD:", "FAULT:")) else ""
            log.info("gate mode %s -> %s (%s) jmax=%s miss=%s", self._last_mode, mode, why or last,
                     st.get("jmax"), st.get("miss"))
            if mode in ("HOLD", "FAULT"):
                # D-52: a decision row for the event, built only from the state frame
                await self._on_decision({
                    "t": "decision", "seq": None, "verdict": mode, "rule": why or None,
                    "sent": "(no command: watchdog event)",
                    "reply": f"mode={mode} hb={st.get('hb')} jmax={st.get('jmax')} last={last}",
                    "asked": None, "source": "event"})
        self._last_mode = mode if isinstance(mode, str) else self._last_mode
        await self.broadcast({"t": "state", **st})

    def _on_table(self) -> None:
        """The table changed (held, target or a spot): tell every browser. Called from
        synchronous code, so the send is scheduled."""
        try:
            task = asyncio.get_running_loop().create_task(self.broadcast(self.table.frame()))
        except RuntimeError:
            return
        self._table_tasks.add(task)
        task.add_done_callback(self._table_tasks.discard)

    async def _on_paneld_connect(self, _arg: object) -> None:
        """paneld sends the boot lines again on every connection: start a fresh copy."""
        self.boot.clear()
        await self.broadcast({"t": "boot_reset"})

    async def _on_boot(self, line: str) -> None:
        self.boot.append(line)
        await self.broadcast({"t": "boot", "line": line})

    async def _on_decision(self, d: dict[str, object]) -> None:
        d.setdefault("at", int(time.time() * 1000))       # when it happened, not when a page saw it
        self.decisions.append(d)
        self.decisions_all.append(d)
        await self.broadcast(d)

    async def _on_chat(self, who: str, text: str) -> None:
        msg = {"t": "chat", "who": who, "text": text, "at": int(time.time() * 1000)}
        self.chats.append(msg)
        await self.broadcast(msg)

    async def join(self, ws: Socket) -> None:
        """A new browser: catch it up, then add it to the broadcast set."""
        await ws.send_json(self.link())
        await ws.send_json(self.table.frame())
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
        self._plan.add_done_callback(lambda _t: self.table.set_target(None))
        return True

    async def _operator(self, verb: str) -> Result:
        res = await self.paneld.admin(verb)
        await self._on_decision(decision(verb, res, "operator", None))
        return res

    async def handle(self, msg: dict[str, Any]) -> None:
        t = msg.get("t")
        if t == "estop":
            await self._cancel_plan()            # stop planning first, then stop the arm
            res = await self._operator("ESTOP")
            if isinstance(res, Ok):
                self.table.arm_lost()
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
