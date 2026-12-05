"""The WebSocket bridge (D-41) with fake QNX links: catch-up on connect, state frames,
quick actions, operator ESTOP/RESUME, say, planner switch."""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi.testclient import TestClient

from bridle_host.app import create_app
from bridle_host.bridge.qnx_link import Ok, PlanOk
from bridle_host.bridge.ws import Hub
from bridle_host.config import Config
from bridle_host.planner import scene

CFG = Config(planner="mock", llm_key="", llm_model="", llm_budget_usd=2.0, qnx_host="x", aiproxy_port=1,
             paneld_port=2, host_port=0)


class FakeLink:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.arm = list(scene.POSES["rest"])

    async def command(self, verb: str, args: str = ""):
        return await self._ok(f"{verb} seq={len(self.lines) + 1}" + (f" {args}" if args else ""))

    async def templated(self, template: str):
        return await self._ok(template)

    async def raw(self, line: str):
        return await self._ok(line)

    async def plan(self, steps: list[tuple[str, str]]):
        return "PLAN", PlanOk(line=f"PLAN ok n={len(steps)}", n=len(steps))

    async def _ok(self, line: str):
        self.lines.append(line)
        if line.startswith("MOVE"):
            self.arm = [float(v) for v in line.split("j=")[1].split()[0].split(",")]
        return line, Ok(line=f"OK seq={len(self.lines)} eta=0", seq=len(self.lines), eta_ms=0)

    async def close(self) -> None:
        pass


class FakePaneld:
    def __init__(self, link: FakeLink) -> None:
        self.link = link
        self.on_state: Any = None
        self.on_boot: Any = None
        self.admin_sent: list[str] = []
        self._task: asyncio.Task | None = None

    @property
    def last_state(self) -> dict[str, object]:
        return {"mode": "ARMED", "j": self.link.arm, "frac": 1.0, "tick": 1}

    def state_age_s(self) -> float:
        return 0.0

    def start(self) -> None:
        async def run() -> None:
            await self.on_boot("armgate: ready (HOLD)")
            while True:
                await self.on_state(self.last_state)
                await asyncio.sleep(0.05)
        self._task = asyncio.create_task(run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def admin(self, verb: str):
        self.admin_sent.append(verb)
        return Ok(line="OK seq=0 eta=0", seq=0, eta_ms=0)


def client() -> tuple[TestClient, FakeLink, FakePaneld]:
    link = FakeLink()
    pan = FakePaneld(link)
    hub = Hub(CFG, aiproxy=link, paneld=pan, heartbeat=False)  # type: ignore[arg-type]
    return TestClient(create_app(hub)), link, pan


def collect(ws, until, limit: int = 400) -> list[dict]:
    got = []
    for _ in range(limit):
        m = ws.receive_json()
        got.append(m)
        if until(m, got):
            break
    return got


def test_connect_catches_up_then_streams_state() -> None:
    tc, _, _ = client()
    with tc, tc.websocket_connect("/ws") as ws:
        first = ws.receive_json()
        assert first["t"] == "link" and first["planner"] == "mock" and first["permissive"] is False
        got = collect(ws, lambda m, g: sum(x["t"] == "state" for x in g) >= 3)
        assert any(m["t"] == "boot" and m["line"] == "armgate: ready (HOLD)" for m in got)
        st = [m for m in got if m["t"] == "state"][0]
        assert st["mode"] == "ARMED" and st["j"] == list(scene.POSES["rest"])


def test_quick_bring_cup_emits_decisions_and_chat() -> None:
    tc, link, _ = client()
    with tc, tc.websocket_connect("/ws") as ws:
        ws.send_json({"t": "quick", "id": "bring_cup"})
        got = collect(ws, lambda m, g: m["t"] == "chat" and m["text"].startswith("Here it is"))
        decisions = [m for m in got if m["t"] == "decision"]
        assert [d["sent"].split()[0] for d in decisions] == ["MOVE", "GRIP", "MOVE"]
        assert all(d["verdict"] == "OK" and d["source"] == "quick" for d in decisions)
        assert decisions[0]["asked"]["j"] == list(scene.POSES["cup"])
        assert link.arm == list(scene.POSES["your_hand"])


def test_estop_and_resume_go_only_to_paneld() -> None:
    tc, link, pan = client()
    with tc, tc.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"t": "estop"})
        ws.send_json({"t": "resume"})
        got = collect(ws, lambda m, g: sum(x["t"] == "decision" for x in g) >= 2)
        ds = [m for m in got if m["t"] == "decision"]
        assert [(d["sent"], d["source"], d["verdict"]) for d in ds] == [
            ("ESTOP", "operator", "OK"), ("RESUME", "operator", "OK")]
        assert pan.admin_sent == ["ESTOP", "RESUME"]
        assert not any(l.startswith(("RESUME", "ESTOP")) for l in link.lines)  # never via aiproxy


def test_say_echoes_and_runs_the_mock_planner() -> None:
    tc, link, _ = client()
    with tc, tc.websocket_connect("/ws") as ws:
        ws.send_json({"t": "say", "text": "Bring me my cup."})
        got = collect(ws, lambda m, g: m["t"] == "chat" and m["text"].startswith("Here it is"))
        chats = [m for m in got if m["t"] == "chat"]
        assert {k: v for k, v in chats[0].items() if k != "at"} == {"t": "chat", "who": "you", "text": "Bring me my cup."}
        assert isinstance(chats[0]["at"], int)   # the host's time, so a late page shows the true time
        assert len(link.lines) == 3


def test_planner_switch_and_unknown_messages() -> None:
    tc, _, _ = client()
    with tc, tc.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"t": "planner", "mode": "permissive"})
        got = collect(ws, lambda m, g: m["t"] == "link")
        assert got[-1]["permissive"] is True
        ws.send_json({"t": "fly"})
        got = collect(ws, lambda m, g: m["t"] == "chat" and "Unknown" in m["text"])
        assert got[-1]["who"] == "system"
        ws.send_text("not json")      # ignored, the socket stays open
        ws.send_json({"t": "quick", "id": "nope"})
        got = collect(ws, lambda m, g: m["t"] == "chat" and "Unknown quick" in m["text"])
        assert got


def test_one_plan_at_a_time() -> None:
    tc, link, _ = client()
    with tc, tc.websocket_connect("/ws") as ws:
        ws.send_json({"t": "quick", "id": "bring_cup"})
        ws.send_json({"t": "quick", "id": "rest"})
        got = collect(ws, lambda m, g: m["t"] == "chat" and m["text"].startswith("Here it is"))
        assert any(m["t"] == "chat" and "Still busy" in m["text"] for m in got)
        assert len(link.lines) == 3   # the second plan never started


# ------------------------------------------------------------------ /api/health

from types import SimpleNamespace  # noqa: E402


def test_health_all_four_checks_pass_with_mock_planner() -> None:
    tc, link, pan = client()
    link.connected = True
    with tc:
        tc.app.state.hub.heartbeat = SimpleNamespace(status=SimpleNamespace(age_s=lambda: 0.05),
                                                     stop=lambda: asyncio.sleep(0))
        body = tc.get("/api/health").json()
    assert [c["id"] for c in body["checks"]] == ["vm", "gate", "data", "planner"]
    assert [c["label"] for c in body["checks"]] == ["QNX virtual machine", "Safety gate (armgate)",
                                                    "Live arm data", "Claude the planner"]
    assert body["all_ok"] is True


def test_health_reports_a_silent_gate_and_a_missing_key() -> None:
    link = FakeLink()
    link.connected = True
    cfg = Config(planner="claude", llm_key="", llm_model="", llm_budget_usd=2.0, qnx_host="x", aiproxy_port=1,
                 paneld_port=2, host_port=0)
    hub = Hub(cfg, aiproxy=link, paneld=FakePaneld(link), heartbeat=False)  # type: ignore[arg-type]
    with TestClient(create_app(hub)) as tc:
        body = tc.get("/api/health").json()
    checks = {c["id"]: c for c in body["checks"]}
    assert checks["gate"]["ok"] is False and checks["gate"]["fix"]
    assert checks["planner"]["ok"] is False
    assert checks["planner"]["fix"] == "Add BRIDLE_LLM_KEY to .env"
    assert body["all_ok"] is False
    assert "llm_key" not in str(body)


def test_hold_becomes_an_event_decision() -> None:
    link = FakeLink()
    hub = Hub(CFG, aiproxy=link, paneld=FakePaneld(link), heartbeat=False)  # type: ignore[arg-type]
    got: list = []
    hub.decisions_all = got
    asyncio.run(hub._on_state({"mode": "ARMED", "hb": 40, "jmax": 900, "last": "OK:-:5"}))
    asyncio.run(hub._on_state({"mode": "HOLD", "hb": 301, "jmax": 900, "last": "HOLD:R-WDG-01:0"}))
    asyncio.run(hub._on_state({"mode": "HOLD", "hb": 401, "jmax": 900, "last": "HOLD:R-WDG-01:0"}))
    assert len(got) == 1                                   # one event per change, not per frame
    ev = got[0]
    assert (ev["source"], ev["verdict"], ev["rule"]) == ("event", "HOLD", "R-WDG-01")
    assert ev["sent"] == "(no command: watchdog event)" and "hb=301" in ev["reply"]


def test_a_paneld_reconnect_starts_a_fresh_boot_log() -> None:
    link = FakeLink()
    hub = Hub(CFG, aiproxy=link, paneld=FakePaneld(link), heartbeat=False)  # type: ignore[arg-type]
    asyncio.run(hub._on_boot("armsim: attached /dev/motor"))
    asyncio.run(hub._on_paneld_connect(None))
    asyncio.run(hub._on_boot("armsim: attached /dev/motor"))
    assert list(hub.boot) == ["armsim: attached /dev/motor"]       # not duplicated
