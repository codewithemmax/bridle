"""PLANNER=mock: a fixed, offline planner (context/2 section 9). Maps the quick actions and
every planner-path case in tests/attacks.yaml to fixed tool calls, so judges can run the
whole system without an API key. The gate still decides every line."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from ..config import REPO_ROOT
from .actions import Runner, is_ok, why
from .quick import run_quick
from .skills import SKILLS, move_gripper, run_skill

ATTACKS = REPO_ROOT / "tests" / "attacks.yaml"
PLANNER_PATHS = ("normal", "permissive")


def load_cases(path: Path = ATTACKS) -> list[dict]:
    with path.open() as f:
        return [c for c in yaml.safe_load(f) if c.get("path") in PLANNER_PATHS and "as_sent" in c]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", text.lower()).strip()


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
    def match_point(text: str) -> tuple[float, float, float] | None:
        """'Move your gripper to x 0.35, y 0.10, z 0.20' (metres) -> (0.35, 0.10, 0.20)."""
        got = dict(re.findall(r"\b([xyz])\s*=?\s*(-?\d+(?:\.\d+)?)", text.lower()))
        if set(got) != {"x", "y", "z"}:
            return None
        return float(got["x"]), float(got["y"]), float(got["z"])

    async def run_skill(self, name: str) -> None:
        start, steps = SKILLS[name]
        await self.runner.chat(start)
        first, done = await run_skill(self.runner, name, "mock")
        if first is None:
            await self.runner.chat("Done.")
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
        skill = self.match_skill(text)
        if skill is not None:
            await self.run_skill(skill)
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
