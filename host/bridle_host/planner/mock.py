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
