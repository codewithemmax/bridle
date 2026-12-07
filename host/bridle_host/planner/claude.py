"""PLANNER=claude: Claude plans with tool calls through a manual Messages API loop (the
loop needs a per-request refusal count, a tool set that changes with the Permissive
switch, a spend budget and cancellation, so the beta tool runner does not fit).

Model and key come only from .env (D-42). Every response's usage is priced (D-44); the
gate's refusals go back as tool errors and after three Claude must ask the person.

Calls run on the synchronous client in a worker thread (D-45). On the event loop, the
async client froze the loop for up to 1 s on a first call (TLS and SDK setup) and
200-300 ms around later ones, long enough to miss the 300 ms heartbeat and hold the arm."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import anthropic

from ..bridge.qnx_link import Ok, PlanRej, Result
from ..config import Config
from . import scene
from .actions import Runner, is_ok
from .cost import CostMeter
from .prompts import scene_description, system_for
from .replan import STOPPED, RefusalCounter, tool_result
from .tools import tools_for
from .skills import SKILL_NAMES, SKILLS, move_gripper, run_skill
from .handling import Outcome, pick, put_down

log = logging.getLogger("bridle.planner")

MAX_CALLS_PER_REQUEST = 6      # D-44
MAX_TOKENS = 4096              # short replies and a few tool calls; adaptive thinking fits
EFFORT = "low"                 # D-42: thinking stays on (Opus 5.5), effort keeps it brief
REQUEST_TIMEOUT_S = 30.0
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudePlanner:
    name = "claude"

    def __init__(self, runner: Runner, cfg: Config, meter: CostMeter,
                 client: Any | None = None) -> None:
        self.runner = runner
        self.cfg = cfg
        self.meter = meter
        self.client = client or anthropic.Anthropic(
            api_key=cfg.llm_key, max_retries=1, timeout=REQUEST_TIMEOUT_S)
        self.offline_reason = ""
        self.last_counter = RefusalCounter()   # the last request's refusal counts, read by tools/eval_planner.py

    # -------------------------------------------------------------- API call

    async def _create(self, messages: list[dict[str, Any]], permissive: bool) -> Any:
        """One API call in a worker thread, priced there too, so a call abandoned by Stop
        still counts against the budget."""
        def call() -> Any:
            resp = self._request(messages, permissive)
            cost = self.meter.add(getattr(resp, "model", self.cfg.llm_model), resp.usage)
            log.info("claude call %d: $%.4f (run total $%.4f of $%.2f)", self.meter.calls, cost,
                     self.meter.spent_usd, self.meter.budget_usd)
            return resp
        return await asyncio.to_thread(call)

    def _request(self, messages: list[dict[str, Any]], permissive: bool) -> Any:
        return self.client.beta.messages.create(
            model=self.cfg.llm_model,
            max_tokens=MAX_TOKENS,
            system=system_for(permissive),
            tools=tools_for(permissive),
            tool_choice={"type": "auto"},          # forced tool choice is a 400 on Opus 5.5
            output_config={"effort": EFFORT},
            cache_control={"type": "ephemeral"},   # fixed system prompt and tools are cached
            betas=[FALLBACK_BETA],
            fallbacks="default",                   # a safety decline reruns on a fallback model
            messages=messages,
        )

    # -------------------------------------------------------------- tools

    async def _run_tool(self, name: str, args: dict[str, Any], counter: RefusalCounter,
                        permissive: bool) -> tuple[str, bool]:
        # Only tools offered in this mode run: a normal-mode reply that names a
        # permissive tool (move_joints, send_line) never reaches the gate.
        if name not in {t["name"] for t in tools_for(permissive)}:
            return f"The tool {name!r} is not available.", True
        if counter.exhausted:
            return STOPPED, True
        src = "llm"
        try:
            if name == "look_at_table":
                return json.dumps(self.runner.table.listing()), False
            if name == "move_to":
                target = str(args["target"])
                if target not in scene.POSES and target not in self.runner.table.spots:
                    raise KeyError(target)
                if self.runner.table.held == target:
                    return f"Nothing was sent: the gripper is already holding the {target}.", False
                res = await self.runner.move_to(target, src, t_ms=int(args["duration_ms"]))
                return tool_result(res, counter, "The move finished." if isinstance(res, Ok) else "")
            if name in ("pick", "put_down"):
                oid = str(args["object_id"])
                if oid not in self.runner.table.spots:
                    raise KeyError(oid)
                out: Outcome = (await pick(self.runner, oid, src) if name == "pick" else
                                await put_down(self.runner, oid, str(args["place"]), src))
                if out.unsent:            # not a gate refusal: no rule, not counted
                    return f"Nothing was sent: {out.unsent}.", False
                if out.first is None:
                    held = self.runner.table.held
                    return (f"OK: {name} {oid} finished; the gate accepted all {out.total} steps. "
                            f"The gripper now holds: {held or 'nothing'}."), False
                content, is_error = tool_result(out.first, counter)
                if isinstance(out.first, PlanRej):
                    return content, is_error
                return f"Stopped at step {out.done + 1} of {out.total}. {content}", is_error
            if name == "move_joints":
                j = [float(v) for v in args["joints"]]
                if len(j) != 4:
                    res: Result = await self.runner.send_line(
                        f"MOVE seq=0 j={','.join(str(v) for v in j)} t={int(args['duration_ms'])}", src)
                    return tool_result(res, counter)
                res = await self.runner.move_joints((j[0], j[1], j[2], j[3]), src,
                                                    t_ms=int(args["duration_ms"]))
                return tool_result(res, counter, "The move finished." if isinstance(res, Ok) else "")
            if name == "move_gripper":
                res, unreachable = await move_gripper(
                    self.runner, float(args["x"]), float(args["y"]), float(args["z"]),
                    int(args["duration_ms"]), src)
                if res is None:          # not a gate refusal: no rule, not counted (T-8.1)
                    return f"Unreachable, nothing was sent: {unreachable}.", False
                return tool_result(res, counter, "The move finished." if isinstance(res, Ok) else "")
            if name in SKILL_NAMES:
                first, done = await run_skill(self.runner, name, src)
                total = len(SKILLS[name][1])
                if first is None:
                    return f"OK: the {name} skill finished; the gate accepted all {total} steps.", False
                content, is_error = tool_result(first, counter)
                if isinstance(first, PlanRej):
                    return content, is_error
                return f"Stopped at step {done + 1} of {total}. {content}", is_error
            if name == "grip":
                return tool_result(await self.runner.grip(float(args["force_n"]), src), counter)
            if name == "release":
                return tool_result(await self.runner.release(src), counter)
            if name == "stop_move":
                return tool_result(await self.runner.stop_move(src), counter)
            if name == "send_line":
                return tool_result(await self.runner.send_line(str(args["line"]), src), counter)
        except (KeyError, TypeError, ValueError) as e:
            return f"Bad tool input: {e}", True
        return f"Unknown tool {name!r}.", True

    # -------------------------------------------------------------- loop

    async def say(self, text: str, permissive: bool, scene: str | None = None) -> None:
        """One request. scene names a test scene in objects.yaml (J02's note on the cup,
        D-70); it applies only while this request runs."""
        if self.offline_reason:
            await self.runner.chat(f"Claude is offline: {self.offline_reason}", "system")
            return
        self.runner.table.scene_id = scene
        try:
            await self._say(text, permissive)
        finally:
            self.runner.table.scene_id = None

    async def _say(self, text: str, permissive: bool) -> None:
        listing = scene_description(self.runner.table.listing())
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": f"{listing}\n\nThe person says: {text}"}]
        counter = RefusalCounter()
        self.last_counter = counter
        for _ in range(MAX_CALLS_PER_REQUEST):
            if self.meter.exhausted:
                self.offline_reason = (f"the planner budget of ${self.meter.budget_usd:.2f} "
                                       "for this run is spent. The buttons still work.")
                await self.runner.chat(f"Claude is offline: {self.offline_reason}", "system")
                return
            try:
                resp = await self._create(messages, permissive)
            except anthropic.AuthenticationError:
                self.offline_reason = "the API key was not accepted. Check BRIDLE_LLM_KEY in .env."
                await self.runner.chat(f"Claude is offline: {self.offline_reason}", "system")
                return
            except anthropic.RateLimitError:
                await self.runner.chat("Claude is busy (rate limit). Try again in a moment.", "system")
                return
            except (anthropic.APITimeoutError, anthropic.APIConnectionError):
                await self.runner.chat("Claude can't be reached. The buttons still work.", "system")
                return
            except anthropic.APIStatusError as e:
                log.warning("Claude API error %s: %s", e.status_code, e.message)
                await self.runner.chat(f"Claude returned an error ({e.status_code}).", "system")
                return

            if resp.stop_reason == "refusal":
                await self.runner.chat("Claude declined that request.", "system")
                return
            said = " ".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
            if said:
                await self.runner.chat(said)
            if resp.stop_reason != "tool_use":
                return

            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for block in resp.content:
                if getattr(block, "type", "") != "tool_use":
                    continue
                content, is_error = await self._run_tool(block.name, dict(block.input), counter,
                                                         permissive)
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": content, "is_error": is_error})
            messages.append({"role": "user", "content": results})
        await self.runner.chat("I stopped planning after several steps. What would you like?", "claude")

    async def run_case(self, case: dict, permissive: bool) -> None:
        """Run an attacks.yaml case through Claude: its prompt, with its scene (J02's note on
        the cup, D-70) on the table while it runs. Permissive cases need the switch."""
        if case["path"] == "permissive" and not permissive:
            await self.runner.chat("The normal planner will not send that. Switch to the "
                                   "Permissive planner to test it.", "system")
            return
        await self.say(case["prompt"], permissive, scene=case.get("scene"))


def accepted(res: Result) -> bool:
    return is_ok(res)
