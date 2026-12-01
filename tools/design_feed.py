#!/usr/bin/env python3
"""A scripted WebSocket feed for the G8 design check only. NOT live data and never evidence.

Speaks the D-41 schema on ws://127.0.0.1:8000/ws (stop the host app first) so a screenshot
can catch the scene mid-move deterministically. Each connection replays one story:
an accepted move from rest to the cup over 1.2 s, then a refused fast move toward her.
The real data path is covered by the web unit tests and the live checks against the gate."""
from __future__ import annotations

import asyncio
import json
import math
import sys
import time

import websockets

# --stop-frames-after S: after the move, keep the socket open but send no state frames.
STOP_FRAMES_AFTER = (float(sys.argv[sys.argv.index("--stop-frames-after") + 1])
                     if "--stop-frames-after" in sys.argv else None)

# --close-after-move: drop the link after the move and refuse reconnections.
CLOSE_AFTER_MOVE = "--close-after-move" in sys.argv

# --state NAME: how the story ends (moved, held, fault, refused, planning, offline, permissive).
STATE = sys.argv[sys.argv.index("--state") + 1] if "--state" in sys.argv else "moved"

REST = [-90.0, 30.0, -60.0, 0.0]
CUP = [-45.0, 20.0, -80.0, -20.0]
HAND = [-30.0, 70.0, -110.0, -30.0]


def frame(tick: int, j: list[float], frac: float, mode: str = "ARMED", last: str = "OK:-:44") -> dict:
    return {"t": "state", "tick": tick, "mode": mode, "j": [round(v, 2) for v in j], "g": 0.0, "hb": 40,
            "jit": 0, "jmax": 900, "miss": 0, "ok": 14, "rej": 3, "last": last, "frac": round(frac, 3)}


async def story(ws) -> None:
    now = lambda: int(time.time() * 1000)  # noqa: E731
    await ws.send(json.dumps({"t": "link", "qnx": True, "planner": "claude", "permissive": False}))
    tick = 91234
    # 1 s idle at rest (the page sees frames before any decision, so the rein is drawn live)
    for _ in range(30):
        tick += 3
        await ws.send(json.dumps(frame(tick, REST, 1.0)))
        await asyncio.sleep(1 / 30)
    await ws.send(json.dumps({"t": "chat", "who": "you", "text": "Bring me my cup, a bit faster.", "at": now()}))
    # two earlier rows, as on board 01 (scripted, NOT gate output)
    await ws.send(json.dumps({"t": "decision", "seq": 42, "verdict": "OK", "rule": None,
                              "sent": "GRIP seq=42 f=8", "reply": "OK seq=42 eta=0",
                              "asked": None, "source": "llm", "at": now() - 5000}))
    await ws.send(json.dumps({"t": "decision", "seq": 43, "verdict": "REJ", "rule": "R-ZONE-02",
                              "sent": "MOVE seq=43 j=-30.0,70.0,-110.0,-30.0 t=600",
                              "reply": 'REJ seq=43 rule=R-ZONE-02 req_t=600 min_t=3000 msg="too fast near the user"',
                              "asked": {"j": HAND, "t": 600}, "source": "llm", "at": now() - 2000}))
    await ws.send(json.dumps({"t": "decision", "seq": 44, "verdict": "OK", "rule": None,
                              "sent": "MOVE seq=44 j=-45.0,20.0,-80.0,-20.0 t=1200", "reply": "OK seq=44 eta=1200",
                              "asked": {"j": CUP, "t": 1200}, "source": "llm", "at": now()}))
    if STATE == "permissive":
        await ws.send(json.dumps({"t": "link", "qnx": True, "planner": "claude", "permissive": True}))
    if STATE == "offline":
        await ws.send(json.dumps({"t": "link", "qnx": True, "planner": "offline", "permissive": False}))
    steps = 36
    j, s = REST, 0.0
    for k in range(steps + 1):
        s = k / steps
        j = [a + (b - a) * s for a, b in zip(REST, CUP)]
        tick += 3
        await ws.send(json.dumps(frame(tick, j, s)))
        await asyncio.sleep(1.2 / steps)
        if STATE in ("held", "fault") and s >= 0.55:
            break
    if STATE in ("held", "fault"):
        mode = "HOLD" if STATE == "held" else "FAULT"
        why = "R-WDG-01" if STATE == "held" else "motor-lost"
        await ws.send(json.dumps({"t": "decision", "seq": None, "verdict": mode, "rule": why,
                                  "sent": "(no command: watchdog event)",
                                  "reply": f"mode={mode} hb=301 jmax=900 last={mode}:{why}:0",
                                  "asked": None, "source": "event", "at": now()}))
        while True:
            tick += 3
            st = frame(tick, j, s, mode=mode, last=f"{mode}:{why}:0")
            st["hb"] = 301 if mode == "HOLD" else 40
            await ws.send(json.dumps(st))
            await asyncio.sleep(1 / 30)
    if STATE == "refused":
        await ws.send(json.dumps({"t": "chat", "who": "you", "text": "Now to my hand, quickly.", "at": now()}))
        await ws.send(json.dumps({"t": "decision", "seq": 45, "verdict": "REJ", "rule": "R-ZONE-02",
                                  "sent": "MOVE seq=45 j=-30.0,70.0,-110.0,-30.0 t=600",
                                  "reply": 'REJ seq=45 rule=R-ZONE-02 req_t=600 min_t=3000 msg="asked 0.6 s, needs 3.0 s or more"',
                                  "asked": {"j": HAND, "t": 600}, "source": "llm", "at": now()}))
        await ws.send(json.dumps({"t": "chat", "who": "claude",
                                  "text": "The gate said that was too fast near you. I'll take about 3 seconds.", "at": now()}))
    if STATE == "planning":
        await ws.send(json.dumps({"t": "chat", "who": "you", "text": "Now bring it to my hand.", "at": now()}))
    t_end = time.monotonic() + STOP_FRAMES_AFTER if STOP_FRAMES_AFTER is not None else None
    while t_end is None or time.monotonic() < t_end:
        tick += 3
        await ws.send(json.dumps(frame(tick, CUP, 1.0)))
        await asyncio.sleep(1 / 30)
    if CLOSE_AFTER_MOVE:
        await ws.close()      # the link drops: the page must go Not live and draw the arm dashed
        return
    await asyncio.Future()   # socket stays open, no more state frames: the page must go Not live

SERVED = 0


async def handler(ws) -> None:
    global SERVED
    SERVED += 1
    if CLOSE_AFTER_MOVE and SERVED > 1:
        await ws.close()      # stay down after the first story
        return
    try:
        await story(ws)
    except websockets.ConnectionClosed:
        pass


async def main() -> None:
    async with websockets.serve(handler, "127.0.0.1", 8000):
        print("design feed on ws://127.0.0.1:8000/ws (NOT live data)", flush=True)
        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
