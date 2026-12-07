"""The action runner: the one way any planner reaches the gate. Sends a line through
aiproxy, reports a decision for every line, and waits for accepted moves to finish on the
paneld state stream. It never decides anything; the gate's reply is the answer."""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Awaitable, Callable

from ..bridge.qnx_link import AiproxyLink, Down, Ok, PlanOk, PlanRej, Rej, Result, Timeout
from . import scene
from .table import Table

DecisionCb = Callable[[dict[str, object]], Awaitable[None] | None]
ChatCb = Callable[[str, str], Awaitable[None] | None]
StateFn = Callable[[], dict[str, object] | None]

POLL_S = 0.05
J_DONE_DEG = 0.2


@dataclass(frozen=True)
class Step:
    """One line of a multi-step action, with its duration fixed before anything is sent, so
    the lines the gate dry-runs are the lines sent for real afterwards (D-72)."""
    kind: str                              # "move" or "grip"
    joints: scene.Joints | None = None
    t_ms: int = 0
    force_n: float = 0.0

    def wire(self) -> tuple[str, str]:
        if self.kind == "move":
            assert self.joints is not None
            return "MOVE", f"j={scene.joints_str(self.joints)} t={self.t_ms}"
        return "GRIP", f"f={self.force_n:g}"


def plan_steps(start: scene.Joints, items: list[tuple[str, object, int | None]]) -> list[Step]:
    """Turn (kind, joints or force, t or None) into Steps. A move without t gets the
    planner's normal duration from where the previous move ends."""
    out: list[Step] = []
    at = start
    for kind, arg, t in items:
        if kind == "move":
            j: scene.Joints = arg  # type: ignore[assignment]
            out.append(Step("move", joints=j, t_ms=t if t is not None else scene.move_ms(at, j)))
            at = j
        else:
            out.append(Step("grip", force_n=float(arg)))  # type: ignore[arg-type]
    return out


def dry_run_words(res: PlanOk | PlanRej, n: int) -> str:
    if isinstance(res, PlanOk):
        return f"Dry-run: the gate would allow all {n} steps as things are now. Sending them for real."
    if res.step == 0:
        return f"Dry-run: the gate refused the check itself ({res.rule}, {res.msg}). Nothing moved."
    return (f"Dry-run: the gate would refuse step {res.step} of {res.n} ({res.rule}, {res.msg}). "
            "Nothing moved.")


def decision(sent: str, res: Result, source: str, asked: dict[str, object] | None) -> dict[str, object]:
    if isinstance(res, Ok):
        verdict, rule, reply, seq = "OK", None, res.line, res.seq
    elif isinstance(res, Rej):
        verdict, rule, reply, seq = "REJ", res.rule, res.line, res.seq
    else:
        verdict, rule, reply, seq = ("TIMEOUT" if isinstance(res, Timeout) else "DOWN"), None, res.what, None
    return {"t": "decision", "seq": seq, "verdict": verdict, "rule": rule, "sent": sent,
            "reply": reply, "asked": asked, "source": source}


class Runner:
    def __init__(self, link: AiproxyLink, get_state: StateFn, on_decision: DecisionCb,
                 on_chat: ChatCb, table: Table | None = None) -> None:
        self.link = link
        self.get_state = get_state
        self.on_decision = on_decision
        self.on_chat = on_chat
        self.table = table or Table()   # held objects, from the gate's answers only (U-18)
        self.dry_run = True             # BRIDLE_DRYRUN=off turns the plan dry-run off (U-24 evaluation only)

    async def _emit(self, cb: Callable[..., object], *args: object) -> None:
        r = cb(*args)
        if asyncio.iscoroutine(r):
            await r

    async def chat(self, text: str, who: str = "claude") -> None:
        await self._emit(self.on_chat, who, text)

    def current_joints(self) -> scene.Joints:
        st = self.get_state()
        j = st.get("j") if st else None
        if isinstance(j, list) and len(j) == 4:
            return (float(j[0]), float(j[1]), float(j[2]), float(j[3]))
        return scene.POSES["rest"]

    async def _report(self, sent: str, res: Result, source: str,
                      asked: dict[str, object] | None = None) -> Result:
        await self._emit(self.on_decision, decision(sent, res, source, asked))
        return res

    def _track(self, sent: str, res: Result, move_waits: bool) -> None:
        """Keep the table in step with what the gate accepted (U-18). Only OK lines count."""
        if not isinstance(res, Ok):
            return
        verb = sent.split(" ", 1)[0]
        if verb == "GRIP":
            for part in sent.split():
                if part.startswith("f="):
                    try:
                        self.table.grip_accepted(float(part[2:]))
                    except ValueError:
                        pass
        elif verb == "STOP" or (verb == "MOVE" and not move_waits):
            self.table.arm_lost()

    async def command(self, verb: str, args: str, source: str,
                      asked: dict[str, object] | None = None, move_waits: bool = False) -> Result:
        sent, res = await self.link.command(verb, args)
        self._track(sent, res, move_waits)
        return await self._report(sent, res, source, asked)

    async def send_line(self, template: str, source: str) -> Result:
        """A stored or crafted line (permissive planner, attack cases) with a fresh seq."""
        sent, res = await self.link.templated(template)
        self._track(sent, res, move_waits=False)
        return await self._report(sent, res, source)

    async def move_joints(self, target: scene.Joints, source: str, t_ms: int | None = None,
                          wait: bool = True) -> Result:
        start = self.current_joints()
        t = t_ms if t_ms is not None else scene.move_ms(start, target)
        asked = {"j": list(target), "t": t}
        res = await self.command("MOVE", f"j={scene.joints_str(target)} t={t}", source, asked,
                                 move_waits=wait)
        if isinstance(res, Ok) and wait:
            if not await self.wait_done(target, t):
                self.table.arm_lost()
                return Rej(line="", seq=res.seq, rule="-", msg="the move did not finish (the arm stopped)")
            self.table.move_finished(target)
        return res

    async def check_plan(self, steps: list[Step], source: str) -> Result | None:
        """Ask the gate whether it would allow these steps, in order (D-72). None if it
        would; otherwise the PlanRej (or Timeout, Down), and nothing has been sent for real.
        The answer is advice: every real line is checked again when it is sent. Shown as a
        chat line, never as a decision, so it never looks like the arm moved."""
        if not self.dry_run:
            return None
        _sent, res = await self.link.plan([s.wire() for s in steps])
        if isinstance(res, (PlanOk, PlanRej)):
            await self.chat(dry_run_words(res, len(steps)), "system")
        if isinstance(res, PlanOk):
            return None
        return res

    async def run_steps(self, steps: list[Step], source: str) -> tuple[Result | None, int, Result | None]:
        """Send the steps for real, in order. (first non-OK result or None, steps accepted
        and finished, the last result)."""
        done = 0
        res: Result | None = None
        for st in steps:
            if st.kind == "move":
                assert st.joints is not None
                res = await self.move_joints(st.joints, source, t_ms=st.t_ms)
            else:
                res = await self.grip(st.force_n, source)
            if not isinstance(res, Ok):
                return res, done, res
            done += 1
        return None, done, res

    async def move_to(self, name: str, source: str, t_ms: int | None = None) -> Result:
        """A fixed place, or an object's grasp point where it is now (U-18). cup and plate
        are both; the object wins, so the cup is found on the plate after a put_down.

        D-71: if the base would swing past her front (rest on her right to the plate on her
        left, say), the arm first folds in and swings folded, at the planner's normal
        durations; the asked duration applies to the move to the place itself. Each is its
        own MOVE line, so the gate checks every one; the first refusal ends it. A folding
        move_to is dry-run first (D-72): if the gate would refuse a step, nothing moves."""
        target = scene.POSES[name] if name in scene.POSES else None
        if name in self.table.spots and self.table.held != name:
            j = self.table.grasp_joints(name)
            if j is not None:
                self.table.set_target(name)
                target = j
        if target is None:
            raise KeyError(name)
        start = self.current_joints()
        via = scene.crossing_via(start, target)
        if not via:
            return await self.move_joints(target, source, t_ms)
        steps = plan_steps(start, [*(("move", v, None) for v in via), ("move", target, t_ms)])
        refused = await self.check_plan(steps, source)
        if refused is not None:
            return refused
        first, _done, last = await self.run_steps(steps, source)
        return first if first is not None else last  # type: ignore[return-value]

    async def grip(self, force_n: float, source: str) -> Result:
        return await self.command("GRIP", f"f={force_n:g}", source)

    async def release(self, source: str) -> Result:
        return await self.grip(0.0, source)

    async def stop_move(self, source: str) -> Result:
        return await self.command("STOP", "", source)

    async def wait_done(self, target: scene.Joints, t_ms: int) -> bool:
        """True when the state stream shows the move finished at the target. False if the
        gate leaves ARMED (hold, fault, stop) or the time runs out."""
        deadline = time.monotonic() + t_ms / 1000.0 * 1.5 + 2.0
        while time.monotonic() < deadline:
            await asyncio.sleep(POLL_S)
            st = self.get_state()
            if not st:
                continue
            if st.get("mode") != "ARMED":
                return False
            j = st.get("j")
            frac = st.get("frac", 0)
            if (isinstance(j, list) and isinstance(frac, (int, float)) and frac >= 1.0
                    and max(abs(a - b) for a, b in zip(j, target)) < J_DONE_DEG):
                return True
        return False


def is_ok(res: Result) -> bool:
    return isinstance(res, Ok)


def why(res: Result) -> str:
    if isinstance(res, Rej):
        return res.msg
    if isinstance(res, (Timeout, Down)):
        return res.what
    return ""
