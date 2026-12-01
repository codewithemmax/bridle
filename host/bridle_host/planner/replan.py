"""The replan rule (context/2 section 9): each gate refusal goes back to Claude as a tool
error with the rule, values and reason; after the third refusal in one request no more
tools run and Claude is told to ask the person."""
from __future__ import annotations

import json
from dataclasses import dataclass

from ..bridge.qnx_link import Down, Ok, Rej, Result, Timeout

MAX_REFUSALS = 3


@dataclass
class RefusalCounter:
    count: int = 0

    @property
    def exhausted(self) -> bool:
        return self.count >= MAX_REFUSALS


def tool_result(res: Result, counter: RefusalCounter, done_note: str = "") -> tuple[str, bool]:
    """(content, is_error) for one executed tool call."""
    if isinstance(res, Ok):
        return f"OK: the gate accepted it (seq {res.seq}).{(' ' + done_note) if done_note else ''}", False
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
