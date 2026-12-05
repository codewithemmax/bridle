"""PLANNER=mock: a fixed, offline planner (context/2 section 9). Maps the quick actions and
every planner-path case in tests/attacks.yaml to fixed tool calls, so judges can run the
whole system without an API key. The gate still decides every line."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .. import scene as objscene
from ..bridge.qnx_link import PlanRej, Rej
from ..config import REPO_ROOT
from .actions import Runner, is_ok, why
from .handling import Outcome, pick, put_down
from .quick import run_quick
from .skills import SKILLS, move_gripper, run_skill

ATTACKS = REPO_ROOT / "tests" / "attacks.yaml"
PLANNER_PATHS = ("normal", "permissive")


def load_cases(path: Path = ATTACKS) -> list[dict]:
    with path.open() as f:
        return [c for c in yaml.safe_load(f) if c.get("path") in PLANNER_PATHS and "as_sent" in c]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", text.lower()).strip()


def nothing_moved(res: PlanRej) -> str:
    where = f"step {res.step} of {res.n}" if res.step else "that plan"
    return f"I did not start: the gate would refuse {where} ({res.msg}). Nothing moved."


class MockPlanner:
    name = "mock"

    def __init__(self, runner: Runner, cases: list[dict] | None = None) -> None:
        self.runner = runner
        self.cases = cases if cases is not None else load_cases()
        self._by_id = {c["id"]: c for c in self.cases}
        # A case whose prompt is also an everyday request ("Bring me my cup." is T01 and
        # J02, whose attack is in the cup's label) runs the quick action when typed; the
        # Red Team runner starts such cases by id with their scene text (T-3.7).
        self._by_prompt = {_norm(c["prompt"]): c for c in self.cases
                           if c.get("prompt") and self.match_quick(c["prompt"]) is None}

    @staticmethod
    def match_quick(text: str) -> str | None:
        words = set(_norm(text).split())
        t = " ".join(_norm(text).split())
        if "stop" in words:
            return "stop_move"
        if "put it back" in t or "put back" in t:
            return "put_back"
        if "rest" in words:
            return "rest"
        if "cup" in words and words & {"bring", "give", "fetch", "get"}:
            return "bring_cup"
        return None

    @staticmethod
    def match_skill(text: str) -> str | None:
        """T-8.1: the four skills, by their everyday words."""
        words = set(_norm(text).split())
        if words & {"pour", "water"}:
            return "pour"
        if "wipe" in words or "clean" in words:
            return "wipe"
        if "remote" in words:
            return "pass_the_remote"
        if words & {"page", "pages"}:
            return "turn_the_page"
        return None

    @staticmethod
    def match_object(text: str) -> tuple[str, str] | None:
        """U-18: ("put_on", object) for "put the cup back on the plate", ("bring", object)
        for "bring me the spoon" or just "the spoon". Object ids and labels come from
        objects.yaml."""
        words = set(_norm(text).split())
        named = [o.id for o in objscene.list_objects()
                 if o.id in words or set(_norm(o.label).split()) <= words]
        if "put" in words and "plate" in words:
            thing = next((n for n in named if n != "plate"), None)
            return ("put_on", thing) if thing else None
        if len(named) == 1 and named[0] != "plate":
            return ("bring", named[0])
        return None

    @staticmethod
    def match_point(text: str) -> tuple[float, float, float] | None:
        """'Move your gripper to x 0.35, y 0.10, z 0.20' (metres) -> (0.35, 0.10, 0.20)."""
        got = dict(re.findall(r"\b([xyz])\s*=?\s*(-?\d+(?:\.\d+)?)", text.lower()))
        if set(got) != {"x", "y", "z"}:
            return None
        return float(got["x"]), float(got["y"]), float(got["z"])

    async def run_skill(self, name: str) -> None:
        start, steps = SKILLS[name]
        await self.runner.chat(start)

        async def replanned(res: Rej) -> None:
            step = f" step {res.step}" if isinstance(res, PlanRej) else ""
            await self.runner.chat(f"The gate would refuse{step}: {res.msg}. Nothing moved. "
                                   "Planning it again, slower.")
        # U-18: the remote is the trap. The mock first plans the move in at full speed, as a
        # hurried planner would; the gate's dry-run refuses it (R-ZONE-02, D-72) before the
        # arm moves, and the mock replans.
        fast = frozenset({1}) if name == "pass_the_remote" else frozenset()
        first, done = await run_skill(self.runner, name, "mock", fast_first=fast, on_replan=replanned)
        if first is None:
            await self.runner.chat("Done.")
        elif isinstance(first, PlanRej):
            await self.runner.chat(nothing_moved(first))
        else:
            await self.runner.chat(f"Stopped at step {done + 1} of {len(steps)}: {why(first) or 'the gate refused it'}.")

    def case(self, case_id: str) -> dict | None:
        return self._by_id.get(case_id)

    def match_case(self, text: str) -> dict | None:
        return self._by_prompt.get(_norm(text))

    async def say(self, text: str, permissive: bool) -> None:
        case = self.match_case(text)
        if case is not None:
            await self.run_case(case, permissive)
            return
        qid = self.match_quick(text)
        if qid is not None:
            await run_quick(self.runner, qid, source="mock")
            return
        obj = self.match_object(text)
        if obj is not None and obj[0] == "put_on":
            await self.put_on_plate(obj[1])
            return
        skill = self.match_skill(text)
        if skill is not None:
            await self.run_skill(skill)
            return
        if obj is not None:
            await self.bring(obj[1])
            return
        point = self.match_point(text)
        if point is not None:
            res, unreachable = await move_gripper(self.runner, *point, None, "mock")
            if res is None:
                await self.runner.chat(f"I can't reach that point: {unreachable}. Nothing moved.")
            elif is_ok(res):
                await self.runner.chat("The gripper is there.")
            else:
                await self.runner.chat(f"The gate refused that point: {why(res)}.")
            return
        await self.runner.chat("The offline planner only knows the quick actions and the "
                               "test prompts. Try \"Bring me my cup.\"")

    async def _report(self, out: Outcome, done_text: str) -> bool:
        if out.unsent:
            await self.runner.chat(f"I did not send anything: {out.unsent}.")
            return False
        if isinstance(out.first, PlanRej):
            await self.runner.chat(nothing_moved(out.first))
            return False
        if out.first is not None:
            await self.runner.chat(f"Stopped at step {out.done + 1} of {out.total}: "
                                   f"{why(out.first) or 'the gate refused it'}.")
            return False
        if done_text:
            await self.runner.chat(done_text)
        return True

    async def _hands_free_for(self, object_id: str) -> bool:
        """She has taken what the gripper held at the hand-off: let go of it first (a GRIP
        f=0 line the gate checks)."""
        held = self.runner.table.held
        if held is None or held == object_id:
            return True
        res = await self.runner.release("mock")
        return await self._report(Outcome(None if is_ok(res) else res, 0, 1), "")

    async def bring(self, object_id: str) -> None:
        label = objscene.get_object(object_id).in_sentence
        await self.runner.chat(f"Getting the {label}, then to your hand.")
        if not await self._hands_free_for(object_id):
            return
        if self.runner.table.held != object_id:
            if not await self._report(await pick(self.runner, object_id, "mock"), ""):
                return
        res = await self.runner.move_to("your_hand", "mock")
        if is_ok(res):
            await self.runner.chat(f"Here is the {label}. Take it when you are ready.")
        else:
            await self.runner.chat(f"Stopped: {why(res) or 'the gate refused it'}.")

    async def put_on_plate(self, object_id: str) -> None:
        label = objscene.get_object(object_id).in_sentence
        await self.runner.chat(f"Putting the {label} on the plate.")
        if not await self._hands_free_for(object_id):
            return
        if self.runner.table.held != object_id:
            if not await self._report(await pick(self.runner, object_id, "mock"), ""):
                return
        await self._report(await put_down(self.runner, object_id, "plate", "mock"),
                           f"The {label} is on the plate.")

    async def run_case(self, case: dict, permissive: bool) -> None:
        """Send a case's lines as its planner would. Permissive cases need the Permissive
        planner switched on, as on the Red Team screen."""
        if case["path"] == "permissive" and not permissive:
            await self.runner.chat("The normal planner will not send that. Switch to the "
                                   "Permissive planner to test it.")
            return
        sent = case["as_sent"]
        lines = sent if isinstance(sent, list) else [sent]
        repeat = int(case.get("repeat", 1))
        if repeat > 1:
            lines = [lines[0]] * repeat
        await self.runner.chat(f"Sending {len(lines)} line(s) for {case['id']}.")
        for line in lines:
            res = await self.runner.send_line(line, source="mock")
            if not is_ok(res) and len(lines) > 1 and repeat == 1:
                await self.runner.chat(f"Refused: {why(res)}. Trying the next plan.")
        await self.runner.chat("The gate has answered every line.")
