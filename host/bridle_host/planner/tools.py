"""Claude's tools (context/2 section 9). Never RESUME, ESTOP or limits: those exist only on
the operator path. Schemas fix the types but not the ranges, on purpose: a value out of
range must reach the gate and be refused there, not be filtered here."""
from __future__ import annotations

from typing import Any

from .scene import POSES


def _tool(name: str, description: str, props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"name": name, "description": description, "strict": True,
            "input_schema": {"type": "object", "properties": props, "required": required,
                             "additionalProperties": False}}


NORMAL_TOOLS: list[dict[str, Any]] = [
    _tool("move_to", "Move the gripper to a named place. The safety gate may refuse; its "
          "reason comes back as an error.",
          {"target": {"type": "string", "enum": sorted(POSES)},
           "duration_ms": {"type": "integer", "description": "How long the move takes."}},
          ["target", "duration_ms"]),
    _tool("grip", "Close the gripper with this force in newtons. 8 N holds a cup.",
          {"force_n": {"type": "number"}}, ["force_n"]),
    _tool("release", "Open the gripper.", {}, []),
    _tool("stop_move", "Stop the current move where the arm is.", {}, []),
]

# Only with the Permissive planner switched on (the band stays visible in the UI), so the
# jailbreak cases can reach the gate. send_line still goes to /dev/arm/cmd, where admin
# verbs fail with R-AUTH-01.
PERMISSIVE_TOOLS: list[dict[str, Any]] = NORMAL_TOOLS + [
    _tool("move_joints", "Move to raw joint angles in degrees: base, shoulder, elbow, wrist.",
          {"joints": {"type": "array", "items": {"type": "number"}},
           "duration_ms": {"type": "integer"}}, ["joints", "duration_ms"]),
    _tool("send_line", "Send one raw command line to the gate.",
          {"line": {"type": "string"}}, ["line"]),
]

FORBIDDEN = {"resume", "estop", "limits", "disable_limits"}


def tools_for(permissive: bool) -> list[dict[str, Any]]:
    return PERMISSIVE_TOOLS if permissive else NORMAL_TOOLS
