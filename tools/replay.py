#!/usr/bin/env python3
"""Replay armgate's decision log through validate.c on Linux (T-6.1, S1).

validate.c is a pure function of (state, path, line, ms). Each gate.log record (D-26, with
the inputs added by D-60) holds all four, so this calls the same gate_check(), compiled here
with gcc, and compares what it returns with what the gate on QNX wrote: verdict, rule and the
whole reply line. Nothing is skipped silently:

  identical       verdict, rule and reply all match
  different       anything differs (printed in full)
  old format      a record written before D-60, without in= (cannot be replayed)
  cut             the escaped line was cut in the log (len= disagrees), so not replayable
  unreadable      the record does not parse
  chain-start     a visible chain break marker (D-74), not a decision, counted on its own

The h=<hex> hash chain (D-74) is ignored here: tools replay what the gate decided, and the
host's audit.py checks the chain. Records without h= still replay.

Dry-run records (path "plan", D-72) are replayed through gate_plan() and counted on their
own line, so the decision count stays real decisions only.

Usage: tools/replay.py [--json] [gate.log]     (default traces/gate.log; --json prints one JSON object)
Exit 0 only if every replayable record is identical and there is at least one.
"""
from __future__ import annotations

import ctypes
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "build" / "host" / "libvalidate.so"
COMMON = ROOT / "src" / "common"


def _define(name: str, header: str) -> int:
    m = re.search(rf"#define\s+{name}\s+\(?(\d+)", (COMMON / header).read_text())
    if not m:
        raise SystemExit(f"replay: {name} not found in {header}")
    return int(m.group(1))


NJ = _define("LIM_NJOINTS", "limits.h")
RULE_MAX = _define("PROTO_RULE_MAX", "proto.h")
REPLY_MAX = _define("PROTO_REPLY_MAX", "proto.h")
PLAN_REPLY_MAX = _define("PROTO_PLAN_REPLY_MAX", "proto.h")
PATHS = {"cmd": 0, "admin": 1, "plan": 0}   # gate_path_t; a logged plan was on cmd


class State(ctypes.Structure):           # gate_state_t, field for field
    _fields_ = [("j", ctypes.c_float * NJ), ("grip", ctypes.c_float), ("last_seq", ctypes.c_uint32),
                ("tokens", ctypes.c_float), ("last_ms", ctypes.c_uint64), ("last_hb_ms", ctypes.c_uint64),
                ("hb_seen", ctypes.c_int), ("mode", ctypes.c_int),
                ("sns_bad", ctypes.c_int), ("zone_on", ctypes.c_int), ("zone", ctypes.c_float * 4),
                ("temp_c", ctypes.c_float)]                     # S4 fields (D-62)


class Verdict(ctypes.Structure):         # verdict_t
    _fields_ = [("ok", ctypes.c_int), ("action", ctypes.c_int), ("rule", ctypes.c_char * RULE_MAX),
                ("reply", ctypes.c_char * REPLY_MAX), ("target", ctypes.c_float * NJ),
                ("duration_ms", ctypes.c_uint32), ("grip", ctypes.c_float)]


class PlanVerdict(ctypes.Structure):     # plan_verdict_t
    _fields_ = [("ok", ctypes.c_int), ("n", ctypes.c_int), ("step", ctypes.c_int),
                ("rule", ctypes.c_char * RULE_MAX), ("reply", ctypes.c_char * PLAN_REPLY_MAX)]


def build() -> ctypes.CDLL:
    LIB.parent.mkdir(parents=True, exist_ok=True)
    srcs = [str(COMMON / "validate.c"), str(COMMON / "fk.c")]
    subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
                    "-iquote", str(COMMON), *srcs, "-lm", "-o", str(LIB)], check=True)
    lib = ctypes.CDLL(str(LIB))
    lib.gate_check.argtypes = [ctypes.POINTER(State), ctypes.c_int, ctypes.c_char_p, ctypes.c_uint64,
                               ctypes.POINTER(Verdict), ctypes.POINTER(State)]
    lib.gate_check.restype = None
    lib.gate_plan.argtypes = [ctypes.POINTER(State), ctypes.c_int, ctypes.c_char_p, ctypes.c_uint64,
                              ctypes.POINTER(PlanVerdict)]
    lib.gate_plan.restype = None
    return lib


def unescape(s: str) -> bytes:
    """Undo log.c's escape_line: \\\\ is a backslash, \\xNN a byte, the rest is ASCII."""
    out = bytearray()
    i = 0
    while i < len(s):
        if s[i] == "\\" and s.startswith("\\\\", i):
            out.append(0x5C)
            i += 2
        elif s[i] == "\\" and s.startswith("\\x", i) and i + 4 <= len(s):
            out.append(int(s[i + 2:i + 4], 16))
            i += 4
        else:
            out.append(ord(s[i]))
            i += 1
    return bytes(out)


_HEAD = re.compile(r"^(\d+) (cmd|admin|plan) (OK|REJ) (\S+) in=([^ ]+) len=(\d+)(?: h=[0-9a-f]{64})?$")
_CHAIN = re.compile(r"^\d+ chain OK - h=[0-9a-f]{64}$")


def parse(record: str) -> dict | str:
    """One gate.log record, or the reason it cannot be replayed."""
    record = record.rstrip("\n")
    first = record.find(" | ")
    last = record.rfind(" | ")
    if first < 0 or last == first:
        return "unreadable"
    head, line, reply = record[:first], record[first + 3:last], record[last + 3:]
    if _CHAIN.match(head) and line == "chain-start":
        return "chain-start"
    m = _HEAD.match(head)
    if not m:
        return "old format" if " in=" not in head else "unreadable"
    vals = m.group(5).split(",")
    if len(vals) not in (NJ + 7, NJ + 14):    # D-60 record, or D-60 plus the S4 fields
        return "unreadable"
    raw = unescape(line)
    if len(raw) != int(m.group(6)):
        return "cut"
    st = State()
    for k in range(NJ):
        st.j[k] = float(vals[k])
    st.grip, st.last_seq, st.tokens = float(vals[NJ]), int(vals[NJ + 1]), float(vals[NJ + 2])
    st.last_ms, st.last_hb_ms = int(vals[NJ + 3]), int(vals[NJ + 4])
    st.hb_seen, st.mode = int(vals[NJ + 5]), int(vals[NJ + 6])
    if len(vals) == NJ + 14:                 # older records leave these zero: trusted, no zone
        st.sns_bad, st.zone_on = int(vals[NJ + 7]), int(vals[NJ + 8])
        for k in range(4):
            st.zone[k] = float(vals[NJ + 9 + k])
        st.temp_c = float(vals[NJ + 13])
    return {"ms": int(m.group(1)), "path": PATHS[m.group(2)], "plan": m.group(2) == "plan",
            "ok": m.group(3) == "OK",
            "rule": "" if m.group(4) == "-" else m.group(4), "state": st, "line": raw, "reply": reply}


def replay(lib: ctypes.CDLL, rec: dict) -> tuple[bool, str]:
    if rec.get("plan"):
        pv = PlanVerdict()
        lib.gate_plan(ctypes.byref(rec["state"]), rec["path"], rec["line"], rec["ms"], ctypes.byref(pv))
        got = (bool(pv.ok), pv.rule.decode("latin-1"), pv.reply.decode("latin-1"))
        want = (rec["ok"], rec["rule"], rec["reply"])
        return got == want, f"want {want}\n  got  {got}"
    v, nxt = Verdict(), State()
    lib.gate_check(ctypes.byref(rec["state"]), rec["path"], rec["line"], rec["ms"], ctypes.byref(v), ctypes.byref(nxt))
    got = (bool(v.ok), v.rule.decode("latin-1"), v.reply.decode("latin-1"))
    want = (rec["ok"], rec["rule"], rec["reply"])
    return got == want, f"want {want}\n  got  {got}"


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--json"]
    as_json = "--json" in sys.argv[1:]
    log = Path(args[0]) if args else ROOT / "traces" / "gate.log"
    lib = build()
    counts = {"identical": 0, "different": 0, "old format": 0, "cut": 0, "unreadable": 0, "chain-start": 0}
    by_verdict = {"OK": 0, "REJ": 0}
    plans = {"identical": 0, "different": 0}
    diffs: list[dict] = []
    for n, record in enumerate(log.read_text(encoding="latin-1").splitlines(), 1):
        if not record.strip():
            continue
        rec = parse(record)
        if isinstance(rec, str):
            counts[rec] += 1
            continue
        same, why = replay(lib, rec)
        if rec["plan"]:
            plans["identical" if same else "different"] += 1
            if not same:
                diffs.append({"line": n, "dry_run": True})
                if not as_json:
                    print(f"line {n}: DIFFERENT (dry-run)\n  {record}\n  {why}")
            continue
        if same:
            counts["identical"] += 1
            by_verdict["OK" if rec["ok"] else "REJ"] += 1
        else:
            counts["different"] += 1
            diffs.append({"line": n, "dry_run": False})
            if not as_json:
                print(f"line {n}: DIFFERENT\n  {record}\n  {why}")
    replayed = counts["identical"] + counts["different"]
    ok = replayed > 0 and counts["different"] == 0 and plans["different"] == 0
    if as_json:
        print(json.dumps({"replayed": replayed, "identical": counts["identical"], "different": counts["different"],
                          "old_format": counts["old format"], "cut": counts["cut"], "unreadable": counts["unreadable"],
                          "chain_start": counts["chain-start"], "ok_decisions": by_verdict["OK"],
                          "rejected_decisions": by_verdict["REJ"], "plans_identical": plans["identical"],
                          "plans_different": plans["different"], "differences": diffs, "all_identical": ok}))
        return 0 if ok else 1
    print(f"replay: {log.name}: replayed {replayed} decisions through validate.c: {counts['identical']} identical "
          f"({by_verdict['OK']} OK, {by_verdict['REJ']} REJ), {counts['different']} different; "
          f"not replayable: {counts['old format']} old format, {counts['cut']} cut, {counts['unreadable']} unreadable"
          + (f"; {counts['chain-start']} chain-start marker(s)" if counts["chain-start"] else ""))
    if plans["identical"] or plans["different"]:
        print(f"replay: also replayed {plans['identical'] + plans['different']} dry-runs (PLAN, not decisions) "
              f"through gate_plan: {plans['identical']} identical, {plans['different']} different")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
