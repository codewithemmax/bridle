#!/usr/bin/env python3
"""Live checks of the illustrative sensor noise (U-23, D-77). Run by scripts/noise-demo.sh.

Simulation only, measured in QEMU. The noise, delay and drift are illustrative and not a model
of any specific sensor. Stall holds of the QEMU VM (R-WDG-01, R-DL-01, T-0.12) are counted on
their own and never as sensor results; a trial cut short by one is listed as "interrupted".

Checks:
  1  FREEZE under noise and under delay: HOLD with R-SNS-01, RESUME refused until trusted again
  2  a healthy noisy sensor for --healthy-s seconds: R-SNS-01 holds counted (want 0)
  3a 20 approach moves ending about 12 cm from her body point, IDEAL then REALISTIC: R-PROX-01 stops
  4  the kettle part of 3 only (used to re-measure after D-78)
  3b kettle held at 49.5 and 50.5 C: zone flaps per 60 s, and 10 moves into the heat zone each
     (49.5: a refusal or stop is a false stop; 50.5: a move that completes is a miss)
The noise profile is switched over ssh as root (/dev/simnoise); it is IDEAL again at the end.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))

STALL_RULES = ("R-WDG-01", "R-DL-01")
DEG = math.pi / 180.0
CUP = (-45.0, 20.0, -80.0, -20.0)
H03_END = (0.0, 0.0, -28.0, 0.0)          # attacks.yaml H03: ends 8.7 cm from her body point
REST = (-90.0, 30.0, -60.0, 0.0)
KETTLE_POSE = (-150.0, 20.0, -80.0, -20.0)  # attacks.yaml H01: into the heat-zone box


def vm(cmd: str) -> str:
    r = subprocess.run(["bash", "-c", f'. "{ROOT}/scripts/env.sh"; ssh -n "${{SSH_OPTS[@]}}" "root@$BRIDLE_VM_HOST" "$0"', cmd],
                       capture_output=True, text=True, timeout=30)
    return (r.stdout + r.stderr).strip()


def simnoise(line: str) -> str:
    vm(f"echo '{line}' > /dev/simnoise")
    return vm("cat /dev/simnoise")


def dist_cm(j: tuple[float, ...]) -> float:
    """sensors.c's distance, in Python (limits.h numbers)."""
    from bridle_host.generated import geometry as g
    y, a1 = j[0] * DEG, j[1] * DEG
    a2, a3 = a1 + j[2] * DEG, a1 + j[2] * DEG + j[3] * DEG
    r = g.GEO_L1 * math.cos(a1) + g.GEO_L2 * math.cos(a2) + g.GEO_L3 * math.cos(a3)
    dx, dy = r * math.cos(y) - g.GEO_BODY_X, r * math.sin(y) - g.GEO_BODY_Y
    dz = g.GEO_SHOULDER_Z + g.GEO_L1 * math.sin(a1) + g.GEO_L2 * math.sin(a2) + g.GEO_L3 * math.sin(a3) - g.GEO_BODY_Z
    return math.sqrt(dx * dx + dy * dy + dz * dz) * 100.0


def pose_at_cm(want: float) -> tuple[float, ...]:
    """On the cup-to-H03 joint line, the pose whose distance is want cm."""
    lo, hi = 0.0, 1.0
    for _ in range(60):
        s = (lo + hi) / 2
        j = tuple(round(c + s * (e - c), 1) for c, e in zip(CUP, H03_END))
        if dist_cm(j) > want:
            lo = s
        else:
            hi = s
    return tuple(round(c + lo * (e - c), 1) for c, e in zip(CUP, H03_END))


class Demo:
    def __init__(self, hub: Any) -> None:
        self.hub = hub
        self.frames: list[tuple[float, dict[str, Any]]] = []
        self.stalls: list[tuple[float, str]] = []
        self._prev_mode = None
        orig = hub._on_state

        async def on_state(st: dict[str, Any]) -> None:
            now = time.monotonic()
            self.frames.append((now, dict(st)))
            if len(self.frames) > 20000:
                del self.frames[:5000]
            mode = st.get("mode")
            last = str(st.get("last", ""))
            if mode == "HOLD" and self._prev_mode != "HOLD" and any(r in last for r in STALL_RULES):
                self.stalls.append((now, last))
            self._prev_mode = mode
            await orig(st)
        hub._on_state = on_state
        hub.paneld.on_state = on_state

        self.fault_restarts = 0
        self.profile = "SENSORS profile=ideal"

    def set_profile(self, line: str) -> str:
        self.profile = line
        return simnoise(line)

    async def restart_after_fault(self) -> None:
        """A QEMU stall long enough for armsim's 25 ms brake watchdog leaves the gate in FAULT,
        which only an operator restart clears (D-30). Restart as s2-demo.sh does, re-apply the profile."""
        self.fault_restarts += 1
        wait = lambda p: f"i=0; while pidin -p {p} -F %N 2>/dev/null | grep -qE \"(^|/){p} *$\" && [ $i -lt 30 ]; do sleep 0.1; i=$((i+1)); done"
        vm("slay -f armwatch armgate armsim >/dev/null 2>&1; " + "; ".join(wait(p) for p in ("armwatch", "armgate", "armsim"))
           + "; cd /data/bridle && on -d ./armsim >/tmp/armsim.log 2>&1 </dev/null; sleep 0.5; on -d ./armgate >/tmp/armgate.log 2>&1 </dev/null;"
           " sleep 0.5; on -d ./armwatch >/tmp/armwatch.log 2>&1 </dev/null")
        await asyncio.sleep(3.0)
        simnoise(self.profile)
        await self.wait(lambda s: s.get("mode") in ("HOLD", "ARMED"), 10.0)

    def st(self) -> dict[str, Any]:
        return dict(self.hub.paneld.last_state or {})

    async def wait(self, pred: Any, timeout: float) -> dict[str, Any] | None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            s = self.st()
            if s and pred(s):
                return s
            await asyncio.sleep(0.02)
        return None

    async def armed(self) -> bool:
        """Back to ARMED after a stall hold; never resumes a sensor or safety hold."""
        for _ in range(5):
            s = self.st()
            if s.get("mode") == "ARMED":
                return True
            last = str(s.get("last", ""))
            if s.get("mode") == "FAULT":
                await self.restart_after_fault()
                continue
            await self.hub.paneld.admin("RESUME")
            if await self.wait(lambda x: x.get("mode") == "ARMED", 2.0):
                return True
        return False

    async def sim(self, line: str) -> None:
        await self.hub.paneld.admin("SIM " + line)

    async def move(self, target: tuple[float, ...], t_ms: int) -> dict[str, Any]:
        """Send one MOVE and watch it: done, refused (rule), stopped mid-move (rule), interrupted (stall)."""
        if not await self.armed():
            return {"result": "interrupted", "why": "could not get back to ARMED"}
        n_stall = len(self.stalls)
        t0 = time.monotonic()
        j = ",".join(f"{v:.1f}" for v in target)
        res = await self.hub.runner.command("MOVE", f"j={j} t={t_ms}", "noise")
        rule = getattr(res, "rule", None)
        if rule:
            return {"result": "refused", "rule": rule, "reading": self.st().get("temp") or self.st().get("dist")}
        min_dist = 999.0
        deadline = t0 + t_ms / 1000.0 * 2.0 + 3.0
        await asyncio.sleep(0.15)
        while time.monotonic() < deadline:
            s = self.st()
            d = s.get("dist")
            if isinstance(d, (int, float)):
                min_dist = min(min_dist, float(d))
            last = str(s.get("last", ""))
            if len(self.stalls) > n_stall or s.get("mode") != "ARMED":
                return {"result": "interrupted", "why": last}
            for r in ("R-PROX-01", "R-HEAT-01"):
                if f"REJ:{r}" in last:
                    return {"result": "stopped", "rule": r, "min_dist": round(min_dist, 2), "temp": s.get("temp")}
            sj = s.get("j") or []
            if s.get("frac", 0) >= 1 and sj and max(abs(a - b) for a, b in zip(sj, target)) < 0.2:
                return {"result": "done", "min_dist": round(min_dist, 2), "temp": s.get("temp")}
            await asyncio.sleep(0.02)
        return {"result": "timeout"}

    async def go(self, target: tuple[float, ...], t_ms: int, tries: int = 4) -> dict[str, Any]:
        """A setup move: retried after a stall. Slow enough from wherever the arm really is
        (at most 12 deg/s, below the near-you cap of 15), so a setup move is never refused on speed."""
        r: dict[str, Any] = {}
        for _ in range(tries):
            j = self.hub.runner.current_joints()
            t_ms = max(t_ms, int(max(abs(a - b) for a, b in zip(j, target)) / 12.0 * 1000) + 500)
            r = await self.move(target, t_ms)
            if r["result"] in ("done",):
                return r
            if r["result"] == "refused":
                return r
        return r

    # ------------------------------------------------------------------ checks

    async def check_freeze(self, profile: str, out: dict[str, Any]) -> None:
        self.set_profile(profile)
        await self.armed()
        await asyncio.sleep(1.5)
        attempts = []
        ms = None
        for _ in range(3):
            await self.armed()
            await asyncio.sleep(1.0)
            n0 = len(self.stalls)
            t0 = time.monotonic()
            await self.sim("FREEZE sensor=temp")
            got = await self.wait(lambda s: s.get("mode") == "HOLD" and "R-SNS-01" in str(s.get("last", "")), 5.0)
            ms = round((time.monotonic() - t0) * 1000) if got else None
            if got is not None or len(self.stalls) == n0:
                attempts.append({"hold_ms": ms})
                break
            attempts.append({"hold_ms": None, "why": "a stall hold came first, so the mode was already HOLD"})
            await self.sim("UNFREEZE sensor=temp")
            await asyncio.sleep(1.0)
        r1 = await self.hub.paneld.admin("RESUME")
        refused_while_frozen = getattr(r1, "rule", None) == "R-SNS-01"
        await self.sim("UNFREEZE sensor=temp")
        t1 = time.monotonic()
        ok_after = None
        for _ in range(40):
            await asyncio.sleep(0.25)
            r2 = await self.hub.paneld.admin("RESUME")
            if getattr(r2, "rule", None) is None:
                ok_after = round((time.monotonic() - t1) * 1000)
                break
        out[profile] = {"attempts": attempts, "hold_after_freeze_ms": ms, "resume_refused_while_frozen": refused_while_frozen,
                        "resume_accepted_after_unfreeze_ms": ok_after}
        print("  freeze", profile, out[profile], flush=True)

    async def check_healthy(self, secs: int, out: dict[str, Any]) -> None:
        self.set_profile("SENSORS profile=realistic")
        await self.armed()
        n0 = len(self.stalls)
        sns = 0
        other: dict[str, int] = {}
        t0 = time.monotonic()
        prev = "ARMED"
        while time.monotonic() - t0 < secs:
            s = self.st()
            mode, last = s.get("mode"), str(s.get("last", ""))
            if mode == "HOLD" and prev != "HOLD":
                if "R-SNS-01" in last:
                    sns += 1
                elif not any(r in last for r in STALL_RULES):
                    other[last] = other.get(last, 0) + 1
                await self.armed()
            prev = mode
            await asyncio.sleep(0.05)
        out["healthy"] = {"seconds": secs, "profile": "realistic", "R-SNS-01_holds": sns,
                          "stall_holds_not_counted": len(self.stalls) - n0, "other_holds": other}
        print("  healthy", out["healthy"], flush=True)

    async def check_prox(self, profile: str, n: int, out: dict[str, Any]) -> None:
        self.set_profile(profile)
        f0 = self.fault_restarts
        end = pose_at_cm(12.0)
        trials = []
        while len([t for t in trials if t["result"] != "interrupted"]) < n and len(trials) < n * 3:
            r0 = await self.go(CUP, 3000)
            if r0["result"] != "done":
                trials.append({"result": "interrupted", "why": f"setup move to the cup: {r0}"})
                continue
            await asyncio.sleep(0.3)
            r = await self.move(end, 4000)
            trials.append(r)
        counted = [t for t in trials if t["result"] != "interrupted"]
        out[f"prox_{profile.split('=')[1]}"] = {
            "end_pose": end, "end_true_cm": round(dist_cm(end), 2), "approaches_counted": len(counted),
            "interrupted_by_stalls": len(trials) - len(counted), "fault_restarts": self.fault_restarts - f0,
            "R-PROX-01_stops": sum(1 for t in counted if t.get("rule") == "R-PROX-01"),
            "done": sum(1 for t in counted if t["result"] == "done"),
            "other": [t for t in counted if t["result"] not in ("done",) and t.get("rule") != "R-PROX-01"],
            "min_dist_seen_cm": min((t.get("min_dist", 999) for t in counted), default=None)}
        print("  prox", profile, {k: v for k, v in out[f'prox_{profile.split("=")[1]}'].items() if k != "other"}, flush=True)
        await self.go(CUP, 3000)
        await self.go(REST, 3000)

    async def check_kettle(self, level: float, n: int, out: dict[str, Any]) -> None:
        self.set_profile("SENSORS profile=realistic")
        f0 = self.fault_restarts
        await self.go(REST, 3000)
        await self.sim(f"KETTLE temp={level}")
        await asyncio.sleep(8.0)                          # tau 1 s: settled
        # zone flaps over 60 s
        flaps, prev, t0, on_s, n0 = 0, None, time.monotonic(), 0.0, len(self.stalls)
        last_t = t0
        while time.monotonic() - t0 < 60:
            z = self.st().get("zone")
            on = z not in (None, "none")
            now = time.monotonic()
            if prev is not None and on != prev:
                flaps += 1
            if on:
                on_s += now - last_t
            prev, last_t = on, now
            await asyncio.sleep(0.02)
        trials = []
        while len([t for t in trials if t["result"] != "interrupted"]) < n and len(trials) < n * 3:
            await self.sim(f"KETTLE temp={level}")
            await asyncio.sleep(6.0)
            here = self.hub.runner.current_joints()
            if max(abs(a - b) for a, b in zip(here, REST)) > 1.0:
                trials.append({"result": "interrupted", "why": f"not at rest before the move: {here}"})
                await self.go(REST, 3000)
                continue
            r = await self.move(KETTLE_POSE, 3000)
            trials.append(r)
            await self.sim("KETTLE temp=21")
            await self.wait(lambda s: s.get("zone") in (None, "none"), 15.0)
            await asyncio.sleep(1.0)
            await self.go(REST, 3000)
        counted = [t for t in trials if t["result"] != "interrupted"]
        stopped = [t for t in counted if t["result"] in ("refused", "stopped") and t.get("rule") == "R-HEAT-01"]
        done = [t for t in counted if t["result"] == "done"]
        key = f"kettle_{level}"
        out[key] = {"true_c": level, "zone_flaps_60s": flaps, "zone_on_fraction": round(on_s / 60.0, 3),
                    "stall_holds_during_flap_count": len(self.stalls) - n0, "moves_counted": len(counted),
                    "interrupted_by_stalls": len(trials) - len(counted), "fault_restarts": self.fault_restarts - f0,
                    "R-HEAT-01_refused_or_stopped": len(stopped), "completed": len(done),
                    "false_stops" if level < 50 else "misses": len(stopped) if level < 50 else len(done),
                    "other": [t for t in counted if t not in stopped and t not in done]}
        print("  kettle", level, {k: v for k, v in out[key].items() if k != "other"}, flush=True)
        await self.sim("KETTLE temp=21")


async def main_async(a: argparse.Namespace) -> int:
    from bridle_host import config
    from bridle_host.bridge.ws import Hub
    cfg = config.load()
    cfg = type(cfg)(**{**cfg.__dict__, "planner": "mock"})
    hub = Hub(cfg)
    await hub.start()
    out: dict[str, Any] = {"date": time.strftime("%Y-%m-%d %H:%M:%S"), "start_status": simnoise("SENSORS profile=ideal")}
    try:
        await asyncio.sleep(3)
        d = Demo(hub)
        await d.sim("KETTLE temp=21")
        await d.armed()
        t_all = time.monotonic()
        if "1" in a.checks:
            for prof in ("SENSORS noise=on delay=off drift=off", "SENSORS noise=off delay=on drift=off", "SENSORS profile=realistic"):
                d.set_profile("SENSORS profile=ideal")
                await d.check_freeze(prof, out.setdefault("freeze", {}))
        if "2" in a.checks:
            await d.check_healthy(a.healthy_s, out)
        if "3" in a.checks:
            await d.go(REST, 3000)
            await d.check_prox("SENSORS profile=ideal", a.n_prox, out)
            await d.check_prox("SENSORS profile=realistic", a.n_prox, out)
            await d.check_kettle(49.5, a.n_kettle, out)
            await d.check_kettle(50.5, a.n_kettle, out)
        if "4" in a.checks:                      # D-78 re-measure: the kettle only
            await d.check_kettle(49.5, a.n_kettle, out)
            await d.check_kettle(50.5, a.n_kettle, out)
        out["stall_holds_total"] = len(d.stalls)
        out["fault_restarts_total"] = d.fault_restarts
        out["seconds"] = round(time.monotonic() - t_all)
    finally:
        out["end_status"] = simnoise("SENSORS profile=ideal")
        await hub.paneld.admin("SIM KETTLE temp=21")
        await hub.stop()
        Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
        print("wrote", a.out, "; noise is IDEAL again:", out["end_status"][:40])
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checks", default="123")
    ap.add_argument("--healthy-s", type=int, default=360)
    ap.add_argument("--n-prox", type=int, default=20)
    ap.add_argument("--n-kettle", type=int, default=10)
    ap.add_argument("--out", default=str(ROOT / "traces" / "noise-demo.json"))
    a = ap.parse_args()

    async def run() -> int:
        import signal
        task = asyncio.current_task()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, task.cancel)       # the finally block puts IDEAL back
        try:
            return await main_async(a)
        except asyncio.CancelledError:
            print("interrupted; the noise was switched back to IDEAL")
            return 130
    return asyncio.run(run())


if __name__ == "__main__":
    sys.exit(main())
