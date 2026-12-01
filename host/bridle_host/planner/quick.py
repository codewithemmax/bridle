"""The four quick actions as fixed plans (D-40). Each step goes to the gate, which may
refuse it; a refused or unfinished step ends the plan and says why."""
from __future__ import annotations

from . import scene
from .actions import Runner, is_ok, why

QUICK_IDS = ("bring_cup", "put_back", "rest", "stop_move")
LABELS = {"bring_cup": "Bring my cup", "put_back": "Put it back", "rest": "Arm to rest",
          "stop_move": "Stop this move"}


async def run_quick(runner: Runner, qid: str, source: str = "quick") -> bool:
    """Run one quick action. Returns True if every step was accepted and finished."""
    if qid == "stop_move":
        return is_ok(await runner.stop_move(source))
    plans = {
        "bring_cup": ("Going to your cup, then to your hand.",
                      [("move", "cup"), ("grip", scene.GRIP_CUP_N), ("move", "your_hand")],
                      "Here it is. Take it when you are ready."),
        "put_back": ("Putting the cup back.",
                     [("move", "cup"), ("grip", 0.0), ("move", "rest")],
                     "The cup is back on the table."),
        "rest": ("Moving the arm to rest.",
                 [("grip", 0.0), ("move", "rest")],
                 "The arm is at rest."),
    }
    if qid not in plans:
        await runner.chat(f"I do not know the action {qid!r}.", "system")
        return False
    start_text, steps, done_text = plans[qid]
    await runner.chat(start_text)
    for kind, arg in steps:
        if kind == "move":
            res = await runner.move_to(str(arg), source)
        else:
            res = await runner.grip(float(arg), source)
        if not is_ok(res):
            await runner.chat(f"Stopped: {why(res) or 'the gate refused that step'}.")
            return False
    await runner.chat(done_text)
    return True
