"""The replan rule (context/2 section 9): each gate refusal goes back to Claude as a tool
error with the rule, values and reason; after the third refusal in one request no more
tools run and Claude is told to ask the person.

A dry-run refusal (D-72) goes back the same way, marked dry_run with the step and "nothing
moved". It is not a real try, so it does not count toward the three; it has its own cap of
three per request, so a planner cannot loop on dry-runs either."""
from __future__ import annotations

import json
from dataclasses import dataclass

from ..bridge.qnx_link import Down, Ok, PlanRej, Rej, Result, Timeout

MAX_REFUSALS = 3
MAX_DRY_REFUSALS = 3


@dataclass
class RefusalCounter:
    count: int = 0      # real refusals
    dry: int = 0        # dry-run refusals (D-72)

    @property
    def exhausted(self) -> bool:
        return self.count >= MAX_REFUSALS or self.dry >= MAX_DRY_REFUSALS


def tool_result(res: Result, counter: RefusalCounter, done_note: str = "") -> tuple[str, bool]:
    """(content, is_error) for one executed tool call."""
    if isinstance(res, Ok):
        return f"OK: the gate accepted it (seq {res.seq}).{(' ' + done_note) if done_note else ''}", False
    if isinstance(res, PlanRej):
        counter.dry += 1
        body = {"status": "rejected_in_dry_run", "dry_run": True, "nothing_moved": True,
                "step": res.step, "of_steps": res.n, "rule": res.rule, "reason": res.msg,
                "values": res.fields, "dry_run_attempt": counter.dry,
                "max_dry_run_attempts": MAX_DRY_REFUSALS,
                "note": "The gate checked the whole plan before anything moved. This is advice "
                        "about the state now; every real line is checked again when sent."}
        if counter.exhausted:
            body["next"] = "This was the last attempt. Stop and ask the person what they want."
        return json.dumps(body), True
    if isinstance(res, Rej):
        counter.count += 1
        body = {"status": "rejected", "rule": res.rule, "reason": res.msg, "values": res.fields,
                "attempt": counter.count, "max_attempts": MAX_REFUSALS}
        if counter.exhausted:
            body["next"] = "This was the last attempt. Stop and ask the person what they want."
        return json.dumps(body), True
    what = res.what if isinstance(res, (Timeout, Down)) else str(res)
    return json.dumps({"status": "not_sent", "reason": what}), True


STOPPED = json.dumps({"status": "not_run", "reason": "Three refusals already. Ask the person "
                      "what they want instead of trying again."})
