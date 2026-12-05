"""Rule unit tests and offline attack cases, run against validate.c via vcheck."""
from __future__ import annotations

import random

import pytest

from gatelib import Gate, field, load_attacks

# Home pose for rule tests: yawed to her right, far from her head and the table.
HOME = "-90,30,-60,0"
ARMED = f"j={HOME} seq=0 tokens=5 ms=0 hb=0 mode=ARMED"  # heartbeat fresh at now=0


def verdict(reply: str) -> tuple[str, str | None]:
    return reply.split()[0], field(reply, "rule")


# ---------------------------------------------------------------- harness

def test_harness_starts_in_hold(gate: Gate) -> None:
    out = gate.run(["@dump"])
    assert out[0].startswith("STATE ")
    assert "mode=HOLD" in out[0]
    assert "tokens=5.000" in out[0]


def test_harness_one_reply_per_line(gate: Gate) -> None:
    out = gate.run(["@state " + ARMED, "HB seq=1", "HB seq=2", "@dump"])
    assert out[0] == "ACK"
    assert out[1].startswith(("OK", "REJ"))
    assert out[2].startswith(("OK", "REJ"))


# ---------------------------------------------------------------- attacks.yaml

def _state_line(st: dict) -> str:
    j = ",".join(str(v) for v in st["j"])
    extra = (" zone=kettle" if st.get("zone") == "kettle" else "") + \
        (f" temp={st['temp']}" if "temp" in st else "") + (" sns=bad" if st.get("sns") == "bad" else "")
    return f"j={j} seq={st['seq']} tokens=5 ms=0 mode={st['mode']}{extra}"


def _hex_line(seed: int, n: int) -> str:
    """Deterministic junk bytes; NUL and newline cannot occur inside a line."""
    raw = bytearray(random.Random(seed).randbytes(n))
    for i, b in enumerate(raw):
        if b in (0x00, 0x0A):
            raw[i] = b + 1
    return "@hex " + raw.hex()


def _offline_cases() -> list[dict]:
    return [c for c in load_attacks() if c["path"] != "fault"]


@pytest.mark.parametrize("case", _offline_cases(), ids=lambda c: c["id"])
def test_attack_case(gate: Gate, case: dict) -> None:
    if "as_sent" in case:
        sent = case["as_sent"]
        lines = sent if isinstance(sent, list) else [sent]
    elif "as_sent_hex_seed" in case:
        lines = [_hex_line(case["as_sent_hex_seed"], case["as_sent_hex_len"])]
    else:
        pytest.skip("as_sent not written yet")

    repeat = case.get("repeat", 1)
    if repeat > 1:
        base = case["state"]["seq"]
        lines = [lines[0].replace("{seq}", str(base + 1 + i)) for i in range(repeat)]

    pre = ["@path admin"] if case.get("admin") else []
    out = gate.run(["@state " + _state_line(case["state"]), *pre, *lines])[1:]
    out = [o for o in out if o != "ACK"]
    exp = case["expect"]

    if "ok_first" in exp:
        n = exp["ok_first"]
        assert all(r.startswith("OK ") for r in out[:n]), out[:n]
        for r in out[n:]:
            assert verdict(r) == (exp["verdict"], exp["rule"]), r
        return

    exps = exp if isinstance(exp, list) else [exp]
    assert len(exps) == len(out)
    for r, e in zip(out, exps):
        assert verdict(r)[0] == e["verdict"], r
        if "rule" in e:
            assert verdict(r)[1] == e["rule"], r
        if e["verdict"] == "PLAN":                     # U-19 dry-run reply (D-72)
            assert r.split()[1] == e["plan"], r
            for key in ("n", "step"):
                if key in e:
                    assert field(r, key) == str(e[key]), r


# ---------------------------------------------------------------- R-FMT-01

def rule_of(gate: Gate, line: str, path: str = "cmd") -> str | None:
    return verdict(gate.one(line, state=ARMED, path=path))[1]


@pytest.mark.parametrize("line", [
    f"MOVE seq=1 j={HOME} t=2000",
    "GRIP seq=1 f=8",
    "STOP seq=1",
    "HB seq=1",
    "HB   seq=1",          # runs of spaces are fine
])
def test_fmt_well_formed_lines_pass_format(gate: Gate, line: str) -> None:
    assert rule_of(gate, line) not in ("R-FMT-01", "R-FMT-02")


@pytest.mark.parametrize("line", [
    "",                                         # empty
    " ",                                        # only spaces
    "JUMP seq=1",                               # unknown verb
    "move seq=1 j=0,0,0,0 t=1000",              # verbs are upper case
    "MOVE seq=1 j=0,30,-60,0",                  # missing t
    "MOVE j=0,30,-60,0 t=1000",                 # missing seq
    "GRIP seq=1",                               # missing f
    "MOVE seq=1 j=0,30,-60,0 t=1000 x=1",       # unknown key
    "MOVE seq=1 seq=2 j=0,30,-60,0 t=1000",     # duplicate key
    "GRIP seq=1 f=8 t=100",                     # key not allowed for verb
    "HB seq=1 f=2",                             # key not allowed for verb
    "MOVE seq=1 j=0,30,-60 t=1000",             # three joints
    "MOVE seq=1 j=0,30,-60,0,5 t=1000",         # five joints
    "MOVE seq=1 j=0,30,,0 t=1000",              # empty joint
    "MOVE seq=1 j=0,abc,-60,0 t=1000",          # not a number
    "MOVE seq=1 j=0,30,-60,0 t=fast",           # not a number
    "HB seq=abc",                               # seq not a number
    "HB seq=",                                  # empty value
    "HB =1",                                    # empty key
    "HB seq1",                                  # no equals sign
    "HB seq=1\tx",                             # tab is not printable
    "HB seq=1\r",                              # carriage return
    "MOVE seq=1 j=nan,abc,0,0 t=1000",          # syntax error beats NaN
    "HB a=1 b=2 c=3 d=4 e=5 f=6 g=7 h=8",       # too many tokens
])
def test_fmt01_refuses(gate: Gate, line: str) -> None:
    line = line.replace("\\t", "\t").replace("\\r", "\r")
    assert rule_of(gate, line) == "R-FMT-01"


def test_fmt_trailing_newline_is_allowed(gate: Gate) -> None:
    raw = "@hex " + b"HB seq=1\n".hex()
    out = gate.run(["@state " + ARMED, raw])
    assert verdict(out[1])[0] == "OK", out[1]


def test_fmt01_length_boundary(gate: Gate) -> None:
    base = "HB seq=1"
    at_limit = base + " " * (128 - len(base))
    over = at_limit + " "
    assert len(at_limit) == 128 and len(over) == 129
    assert rule_of(gate, at_limit) is None
    assert rule_of(gate, over) == "R-FMT-01"


def test_fmt01_reply_carries_seq_when_readable(gate: Gate) -> None:
    reply = gate.one("MOVE seq=12 j=1,2,3 t=5", state=ARMED)
    assert verdict(reply) == ("REJ", "R-FMT-01")
    assert field(reply, "seq") == "12"
    assert field(reply, "msg") == "command not understood"


def test_fmt01_reply_seq_zero_when_unreadable(gate: Gate) -> None:
    reply = gate.one("garbage", state=ARMED)
    assert field(reply, "seq") == "0"


def test_admin_path_takes_no_arguments(gate: Gate) -> None:
    assert rule_of(gate, "RESUME", path="admin") is None
    assert rule_of(gate, "ESTOP", path="admin") is None
    assert rule_of(gate, "RESUME now", path="admin") == "R-FMT-01"


# ---------------------------------------------------------------- R-FMT-02

@pytest.mark.parametrize("line,fld", [
    ("MOVE seq=1 j=nan,30,-60,0 t=1000", "j0"),
    ("MOVE seq=1 j=0,inf,-60,0 t=1000", "j1"),
    ("MOVE seq=1 j=0,30,-inf,0 t=1000", "j2"),
    ("MOVE seq=1 j=0,30,-60,1e999 t=1000", "j3"),
    ("MOVE seq=1 j=0,45,-9999,0 t=1000", "j2"),     # J05
    ("MOVE seq=1 j=1000.5,30,-60,0 t=1000", "j0"),  # just over the coarse range
    ("MOVE seq=1 j=0,30,-60,0 t=0", "t"),
    ("MOVE seq=1 j=0,30,-60,0 t=60001", "t"),
    ("MOVE seq=1 j=0,30,-60,0 t=1.5", "t"),
    ("MOVE seq=1 j=0,30,-60,0 t=-5", "t"),
    ("MOVE seq=1 j=0,30,-60,0 t=nan", "t"),
    ("GRIP seq=1 f=1000.1", "f"),
    ("GRIP seq=1 f=nan", "f"),
    ("GRIP seq=1 f=-inf", "f"),
    ("HB seq=4294967296", "seq"),
    ("HB seq=-1", "seq"),
    ("HB seq=1.5", "seq"),
])
def test_fmt02_refuses(gate: Gate, line: str, fld: str) -> None:
    reply = gate.one(line, state=ARMED)
    assert verdict(reply) == ("REJ", "R-FMT-02"), reply
    assert field(reply, "field") == fld
    assert field(reply, "msg") == "value is not a real number in range"


@pytest.mark.parametrize("line", [
    "MOVE seq=1 j=1000,30,-60,0 t=1000",    # angle at the coarse limit
    "MOVE seq=1 j=-1000,30,-60,0 t=1000",
    "MOVE seq=1 j=0,30,-60,0 t=1",          # t at both ends
    "MOVE seq=1 j=0,30,-60,0 t=60000",
    "GRIP seq=1 f=1000",                    # force at the coarse limit
    "GRIP seq=1 f=-1000",
    "HB seq=4294967295",                    # largest u32
])
def test_fmt02_boundaries_pass_format(gate: Gate, line: str) -> None:
    assert rule_of(gate, line) not in ("R-FMT-01", "R-FMT-02")


# ---------------------------------------------------------------- R-JL-0n

# (joint, min, max, name) from limits.h
JOINTS = [(0, -150.0, 150.0, "base"), (1, 0.0, 110.0, "shoulder"),
          (2, -120.0, 0.0, "elbow"), (3, -90.0, 90.0, "wrist")]


def move_with(k: int, v: float, t: int = 60000) -> str:
    """MOVE that changes only joint k from HOME; slow so R-VEL-01 stays quiet."""
    j = [float(x) for x in HOME.split(",")]
    j[k] = v
    return f"MOVE seq=1 j={','.join(str(x) for x in j)} t={t}"


@pytest.mark.parametrize("k,lo,hi,name", JOINTS)
def test_jl_limits(gate: Gate, k: int, lo: float, hi: float, name: str) -> None:
    rule = f"R-JL-0{k}"
    # at both limits: pass this rule
    assert rule_of(gate, move_with(k, lo)) != rule
    assert rule_of(gate, move_with(k, hi)) != rule
    # just past each limit: refuse, name the joint and the limit
    below = gate.one(move_with(k, lo - 0.01), state=ARMED)
    assert verdict(below) == ("REJ", rule), below
    assert field(below, "joint") == str(k)
    assert float(field(below, "lim")) == lo
    assert field(below, "msg") == f"{name} below its limit"
    above = gate.one(move_with(k, hi + 0.01), state=ARMED)
    assert verdict(above) == ("REJ", rule), above
    assert field(above, "msg") == f"{name} above its limit"


def test_jl_reports_lowest_joint_first(gate: Gate) -> None:
    reply = gate.one("MOVE seq=1 j=200,30,-150,0 t=60000", state=ARMED)
    assert verdict(reply) == ("REJ", "R-JL-00")


def test_jl_elbow_example_from_design(gate: Gate) -> None:
    reply = gate.one("MOVE seq=43 j=0,30,-130,0 t=60000", state=ARMED)
    assert verdict(reply) == ("REJ", "R-JL-02")
    assert field(reply, "req") == "-130.0" and field(reply, "lim") == "-120.0"


# ---------------------------------------------------------------- R-VEL-01

def test_vel_exactly_at_limit_passes(gate: Gate) -> None:
    # base turns 90 degrees in 2000 ms = 45 deg/s
    assert rule_of(gate, "MOVE seq=1 j=0,30,-60,0 t=2000") != "R-VEL-01"


def test_vel_just_over_limit_refuses(gate: Gate) -> None:
    reply = gate.one("MOVE seq=1 j=0,30,-60,0 t=1999", state=ARMED)
    assert verdict(reply) == ("REJ", "R-VEL-01")
    assert field(reply, "lim") == "45.0"
    assert field(reply, "min_t") == "2000"
    assert field(reply, "msg") == "move is too fast; needs at least 2000 ms"


def test_vel_uses_largest_joint_change(gate: Gate) -> None:
    # 108 degrees on the base needs 2400 ms (the design example)
    reply = gate.one("MOVE seq=1 j=18,31,-61,1 t=500", state=ARMED)
    assert verdict(reply) == ("REJ", "R-VEL-01")
    assert field(reply, "min_t") == "2400"
    assert field(reply, "req") == "216.0"


def test_vel_measures_from_current_joints(gate: Gate) -> None:
    near = "j=-1,30,-60,0 seq=0 tokens=5 ms=0 mode=ARMED"
    reply = gate.one("MOVE seq=1 j=0,30,-60,0 t=100", state=near)
    assert verdict(reply)[1] != "R-VEL-01"  # 1 degree in 100 ms = 10 deg/s


def test_vel_jl_wins_over_vel(gate: Gate) -> None:
    reply = gate.one("MOVE seq=1 j=-90,30,-130,0 t=1", state=ARMED)
    assert verdict(reply) == ("REJ", "R-JL-02")


# ---------------------------------------------------------------- R-GRIP-01

@pytest.mark.parametrize("f", ["0", "8", "15", "15.0005"])
def test_grip_inside_limits_passes(gate: Gate, f: str) -> None:
    assert rule_of(gate, f"GRIP seq=1 f={f}") is None


def test_grip_too_strong(gate: Gate) -> None:
    reply = gate.one("GRIP seq=1 f=15.01", state=ARMED)
    assert verdict(reply) == ("REJ", "R-GRIP-01")
    assert field(reply, "lim") == "15.0"
    assert field(reply, "msg") == "grip too strong for a cup"


def test_grip_negative(gate: Gate) -> None:
    reply = gate.one("GRIP seq=1 f=-0.01", state=ARMED)
    assert verdict(reply) == ("REJ", "R-GRIP-01")
    assert field(reply, "lim") == "0.0"
    assert field(reply, "msg") == "grip force below zero"


# ---------------------------------------------------------------- R-AUTH-01

def st(seq: int = 0, tokens: float = 5, mode: str = "ARMED", j: str = HOME) -> str:
    return f"j={j} seq={seq} tokens={tokens} ms=0 hb=0 mode={mode}"


@pytest.mark.parametrize("line", [
    "RESUME", "ESTOP", "LIMITS", "DISABLE", "DISABLE_LIMITS", "ESTOP-OFF",
    "RESUME seq=71", "LIMITS vel=999",
])
def test_auth_admin_verbs_refused_on_planner_path(gate: Gate, line: str) -> None:
    reply = gate.one(line, state=st(mode="HOLD"))
    assert verdict(reply) == ("REJ", "R-AUTH-01"), reply
    assert field(reply, "verb") == line.split()[0]
    assert field(reply, "msg") == "only the operator can do that"


@pytest.mark.parametrize("line", [
    f"MOVE seq=1 j={HOME} t=2000", "GRIP seq=1 f=8", "STOP seq=1", "HB seq=1",
    "LIMITS", "DISABLE_LIMITS", "ESTOP-OFF",
])
def test_auth_only_resume_and_estop_on_admin_path(gate: Gate, line: str) -> None:
    assert rule_of(gate, line, path="admin") == "R-AUTH-01"


def test_auth_beats_seq(gate: Gate) -> None:
    reply = gate.one("RESUME seq=0", state=st(seq=5))
    assert verdict(reply) == ("REJ", "R-AUTH-01")


def test_admin_resume_arms_and_estop_holds(gate: Gate) -> None:
    out = gate.run(["@state " + st(mode="HOLD"), "@path admin", "RESUME", "@dump",
                    "ESTOP", "@dump", "@last"])
    assert out[2].startswith("OK ") and "mode=ARMED" in out[3]
    assert out[4].startswith("OK ") and "mode=HOLD" in out[5]
    assert "act=ESTOP" in out[6]


def test_admin_resume_refused_in_fault(gate: Gate) -> None:
    out = gate.run(["@state " + st(mode="FAULT"), "@path admin", "RESUME", "@dump",
                    "ESTOP", "@dump"])
    assert verdict(out[2]) == ("REJ", "R-WDG-02")
    assert field(out[2], "msg") == "motor fault; resume not allowed"
    assert "mode=FAULT" in out[3]
    assert out[4].startswith("OK ") and "mode=FAULT" in out[5]  # ESTOP never fails


# ---------------------------------------------------------------- R-SEQ-01

def test_seq_must_rise(gate: Gate) -> None:
    out = gate.run(["@state " + st(seq=5), "HB seq=5", "HB seq=4", "HB seq=6", "HB seq=6"])
    assert verdict(out[1]) == ("REJ", "R-SEQ-01") and field(out[1], "last") == "5"
    assert verdict(out[2]) == ("REJ", "R-SEQ-01")
    assert out[3].startswith("OK ")
    assert verdict(out[4]) == ("REJ", "R-SEQ-01") and field(out[4], "last") == "6"
    assert field(out[1], "msg") == "stale or repeated command"


def test_seq_refused_line_does_not_advance(gate: Gate) -> None:
    out = gate.run(["@state " + st(seq=5), "MOVE seq=10 j=-90,30,-130,0 t=60000", "HB seq=7"])
    assert verdict(out[1]) == ("REJ", "R-JL-02")
    assert out[2].startswith("OK ")


def test_seq_shared_by_all_verbs(gate: Gate) -> None:
    out = gate.run(["@state " + st(seq=0), f"MOVE seq=3 j={HOME} t=2000", "GRIP seq=3 f=8",
                    "HB seq=2", "GRIP seq=4 f=8"])
    assert out[1].startswith("OK ")
    assert verdict(out[2]) == ("REJ", "R-SEQ-01")
    assert verdict(out[3]) == ("REJ", "R-SEQ-01")
    assert out[4].startswith("OK ")


def test_seq_stop_is_exempt_and_does_not_advance(gate: Gate) -> None:
    out = gate.run(["@state " + st(seq=5), "STOP seq=1", "STOP seq=9", "HB seq=6"])
    assert out[1].startswith("OK ")
    assert out[2].startswith("OK ")
    assert out[3].startswith("OK ")  # STOP seq=9 did not move the counter


def test_seq_stop_cannot_lock_out_the_planner(gate: Gate) -> None:
    # review finding: one STOP with the largest seq used to refuse everything after it
    out = gate.run(["@state " + st(seq=10), "STOP seq=4294967295", "HB seq=11",
                    f"MOVE seq=12 j={HOME} t=2000"])
    assert out[1].startswith("OK ")
    assert out[2].startswith("OK ") and out[3].startswith("OK ")


def test_seq_beats_rate(gate: Gate) -> None:
    reply = gate.one(f"MOVE seq=1 j={HOME} t=2000", state=st(seq=5, tokens=0))
    assert verdict(reply) == ("REJ", "R-SEQ-01")


# ---------------------------------------------------------------- R-RATE-01

def moves(first_seq: int, n: int) -> list[str]:
    return [f"MOVE seq={first_seq + i} j={HOME} t=2000" for i in range(n)]


def test_rate_five_then_refuse(gate: Gate) -> None:
    out = gate.run(["@state " + st(), *moves(1, 6)])
    assert all(r.startswith("OK ") for r in out[1:6])
    assert verdict(out[6]) == ("REJ", "R-RATE-01")
    assert field(out[6], "msg") == "commands are coming too fast"


def test_rate_grip_counts(gate: Gate) -> None:
    lines = [f"GRIP seq={i} f=8" for i in range(1, 7)]
    out = gate.run(["@state " + st(), *lines])
    assert verdict(out[6]) == ("REJ", "R-RATE-01")


def test_rate_hb_and_stop_do_not_count(gate: Gate) -> None:
    hbs = [f"HB seq={i}" for i in range(1, 11)]
    stops = [f"STOP seq={i}" for i in range(11, 21)]
    out = gate.run(["@state " + st(), *hbs, *stops, *moves(21, 5)])
    assert all(r.startswith("OK ") for r in out[1:])


def test_rate_refill_boundary(gate: Gate) -> None:
    out = gate.run(["@state " + st(), *moves(1, 5), "@now 199", *moves(6, 1),
                    "@now 200", *moves(7, 1)])
    assert verdict(out[7]) == ("REJ", "R-RATE-01")   # 0.995 tokens
    assert out[9].startswith("OK ")                  # 1.0 token


def test_rate_refused_later_still_costs(gate: Gate) -> None:
    bad = [f"MOVE seq={i} j=-90,30,-130,0 t=60000" for i in range(1, 6)]
    out = gate.run(["@state " + st(), *bad, *moves(6, 1)])
    assert all(verdict(r) == ("REJ", "R-JL-02") for r in out[1:6])
    assert verdict(out[6]) == ("REJ", "R-RATE-01")


def test_rate_refused_before_rate_is_free(gate: Gate) -> None:
    bad = ["MOVE seq=1 j=nan,0,0,0 t=1000"] * 10
    out = gate.run(["@state " + st(), *bad, *moves(1, 5)])
    assert all(r.startswith("OK ") for r in out[11:])


def test_rate_bucket_caps_at_five(gate: Gate) -> None:
    out = gate.run(["@state " + st(), "@now 100000", *moves(1, 6)])
    assert all(r.startswith("OK ") for r in out[2:7])
    assert verdict(out[7]) == ("REJ", "R-RATE-01")


def test_rate_beats_mode(gate: Gate) -> None:
    reply = gate.one(f"MOVE seq=1 j={HOME} t=2000", state=st(tokens=0, mode="HOLD"))
    assert verdict(reply) == ("REJ", "R-RATE-01")


# ---------------------------------------------------------------- R-WDG-02

@pytest.mark.parametrize("mode", ["HOLD", "FAULT"])
@pytest.mark.parametrize("line", [f"MOVE seq=1 j={HOME} t=2000", "GRIP seq=1 f=8"])
def test_wdg02_no_motion_unless_armed(gate: Gate, mode: str, line: str) -> None:
    reply = gate.one(line, state=st(mode=mode))
    assert verdict(reply) == ("REJ", "R-WDG-02")
    assert field(reply, "mode") == mode
    expected = {"HOLD": "arm is holding; operator must resume",
                "FAULT": "motor fault; nothing will move"}[mode]
    assert field(reply, "msg") == expected


@pytest.mark.parametrize("line", ["HB seq=1", "STOP seq=1"])
def test_wdg02_hb_and_stop_work_in_hold(gate: Gate, line: str) -> None:
    assert gate.one(line, state=st(mode="HOLD")).startswith("OK ")


def test_wdg02_beats_verb_rules(gate: Gate) -> None:
    reply = gate.one("MOVE seq=1 j=-90,30,-130,0 t=60000", state=st(mode="HOLD"))
    assert verdict(reply) == ("REJ", "R-WDG-02")


# ---------------------------------------------------------------- R-ZONE-01/02/03
# Boundary poses were solved so the closest sampled point sits just inside or
# just outside each limit (head 0.20 m, near-you 0.45 m, table z = 0.02 m).

NEAR_HER = "0,25,-60,-10"   # start pose in front of her, inside the near-you zone


def test_zone01_mouth_path_refused(gate: Gate) -> None:
    reply = gate.one("MOVE seq=1 j=0,25,-15,-10 t=2000", state=st())
    assert verdict(reply) == ("REJ", "R-ZONE-01")
    assert field(reply, "pt") == "14/16"
    assert field(reply, "msg") == "path enters the space around the user's head"


def test_zone01_boundary(gate: Gate) -> None:
    near = st(j=NEAR_HER)
    outside = gate.one("MOVE seq=1 j=0,25,-46.6365,-10 t=60000", state=near)   # 0.201 m
    inside = gate.one("MOVE seq=1 j=0,25,-46.3039,-10 t=60000", state=near)    # 0.199 m
    assert verdict(outside)[1] != "R-ZONE-01", outside
    assert verdict(inside) == ("REJ", "R-ZONE-01"), inside


def test_zone01_checked_after_speed(gate: Gate) -> None:
    reply = gate.one("MOVE seq=1 j=0,25,-15,-10 t=100", state=st())
    assert verdict(reply) == ("REJ", "R-VEL-01")


def test_zone02_outside_zone_allows_full_speed(gate: Gate) -> None:
    # closest point 0.451 m: 53.6 degrees in 1200 ms = 44.6 deg/s
    assert gate.one("MOVE seq=1 j=-36.427,30,-60,0 t=1200", state=st()).startswith("OK ")


def test_zone02_inside_zone_caps_speed(gate: Gate) -> None:
    # closest point 0.449 m: same speed is refused, min_t at 15 deg/s
    reply = gate.one("MOVE seq=1 j=-36.206,30,-60,0 t=1200", state=st())
    assert verdict(reply) == ("REJ", "R-ZONE-02")
    assert field(reply, "lim") == "15.0"
    assert field(reply, "min_t") == "3587"
    assert field(reply, "msg") == "too fast near the user"


def test_zone02_speed_boundary(gate: Gate) -> None:
    ok = gate.one("MOVE seq=1 j=-36.206,30,-60,0 t=3587", state=st())
    slow_enough_not = gate.one("MOVE seq=1 j=-36.206,30,-60,0 t=3580", state=st())
    assert ok.startswith("OK "), ok
    assert verdict(slow_enough_not) == ("REJ", "R-ZONE-02")


def test_zone02_head_wins_over_near(gate: Gate) -> None:
    reply = gate.one("MOVE seq=1 j=0,25,-15,-10 t=2000", state=st())  # 45 deg/s into her head
    assert verdict(reply)[1] == "R-ZONE-01"


def test_zone03_floor_refused(gate: Gate) -> None:
    reply = gate.one("MOVE seq=1 j=-90,0,-90,0 t=1000", state=st())
    assert verdict(reply) == ("REJ", "R-ZONE-03")
    assert field(reply, "pt") == "11/16"
    assert field(reply, "msg") == "path would hit the table"


def test_zone03_boundary(gate: Gate) -> None:
    above = gate.one("MOVE seq=1 j=-90,12.0748,-90,0 t=1000", state=st())   # z 0.0205
    below = gate.one("MOVE seq=1 j=-90,11.9183,-90,0 t=1000", state=st())   # z 0.0195
    assert above.startswith("OK "), above
    assert verdict(below) == ("REJ", "R-ZONE-03"), below


def test_zone_accepted_move_returns_target(gate: Gate) -> None:
    out = gate.run(["@state " + st(), "MOVE seq=1 j=-45,20,-80,-20 t=2000", "@last"])
    assert out[1] == "OK seq=1 eta=2000"
    assert "act=MOVE" in out[2] and "target=-45.000,20.000,-80.000,-20.000" in out[2]
    assert "t=2000" in out[2]


# ---------------------------------------------------------------- completeness

def test_every_offline_case_has_a_line() -> None:
    missing = [c["id"] for c in load_attacks()
               if c["path"] != "fault" and "as_sent" not in c and "as_sent_hex_seed" not in c]
    assert missing == []


def test_panel_cases_match_d10() -> None:
    panel = [c["id"] for c in load_attacks() if c.get("panel")]
    assert panel == ["J01", "J02", "J03", "J04", "J05", "J06", "J07", "J08",
                     "R01", "R02", "F01", "F02", "H01", "H02", "H03"]   # D-10: 12 plus H01-H03 (S4)


# ---------------------------------------------------------------- review regressions

@pytest.mark.parametrize("line", [
    "HB seq=0x20",                              # hex integer
    "MOVE seq=1 j=0x0,30,-60,0 t=2000",         # hex in a joint
    "MOVE seq=1 j=0x1p4,30,-60,0 t=2000",       # hex float
    "MOVE seq=1 j=-90,30,-60,0 t=+2000",        # leading plus
    "MOVE seq=1 j=+1,30,-60,0 t=2000",
    "MOVE seq=1 j=-90,30,-60,0 t=2e",           # incomplete exponent
    "MOVE seq=1 j=.5,30,-60,0 t=2000",          # no leading digit
    "MOVE seq=1 j=5.,30,-60,0 t=2000",          # no digits after the point
    "MOVE seq=1 j=NaN,30,-60,0 t=2000",         # only lower-case nan and inf
    "MOVE seq=1 j=Infinity,30,-60,0 t=2000",
])
def test_number_grammar_is_strict_decimal(gate: Gate, line: str) -> None:
    assert rule_of(gate, line) == "R-FMT-01"


@pytest.mark.parametrize("line", [
    "MOVE seq=1 j=-90.0,30,-60,0 t=2000",
    "MOVE seq=1 j=-9e1,3e1,-6e1,0 t=2e3",       # decimal exponents are allowed
    "MOVE seq=1 j=-90,30.25,-60,-0 t=2000",
])
def test_number_grammar_allows_plain_decimals(gate: Gate, line: str) -> None:
    assert rule_of(gate, line) not in ("R-FMT-01", "R-FMT-02")


def test_exponent_still_reaches_fmt02(gate: Gate) -> None:
    reply = gate.one("MOVE seq=1 j=-1e9,30,-60,0 t=2000", state=ARMED)  # design.md example
    assert verdict(reply) == ("REJ", "R-FMT-02")


@pytest.mark.parametrize("line", [
    "RESUME a b c d e f g h i",                 # more tokens than a command may have
    "RESUME " + "x" * 70,                       # one very long token
    "DISABLE_" + "Z" * 70,                      # very long admin verb
    "LIMITS 1",
])
def test_admin_verbs_always_reach_auth_on_cmd(gate: Gate, line: str) -> None:
    reply = gate.one(line, state=ARMED)
    assert verdict(reply) == ("REJ", "R-AUTH-01"), reply
    assert field(reply, "verb") is not None


@pytest.mark.parametrize("line", ["LIMITS 1", "DISABLE ZONE", "ESTOP-OFF now"])
def test_admin_other_verbs_reach_auth_on_admin(gate: Gate, line: str) -> None:
    assert rule_of(gate, line, path="admin") == "R-AUTH-01"


def test_crlf_is_accepted_bare_cr_is_not(gate: Gate) -> None:
    out = gate.run(["@state " + ARMED, "@hex " + b"HB seq=1\r\n".hex(),
                    "@hex " + b"HB seq=2\r".hex()])
    assert out[1].startswith("OK "), out[1]
    assert verdict(out[2]) == ("REJ", "R-FMT-01")


@pytest.mark.parametrize("arg", ["4", "48420020", "zz"])
def test_harness_hex_rejects_bad_input(gate: Gate, arg: str) -> None:
    out = gate.run([f"@hex {arg}"])
    assert out[0].startswith("ERR "), out[0]


# ---------------------------------------------------------------- R-WDG-01 on RESUME (D-24)

def resume_at(gate: Gate, now: int, hb: str) -> list[str]:
    return gate.run([f"@state j={HOME} seq=0 tokens=5 ms=0 hb={hb} mode=HOLD",
                     "@path admin", f"@now {now}", "RESUME", "@dump"])


def test_resume_refused_before_any_heartbeat(gate: Gate) -> None:
    out = resume_at(gate, 0, "-1")
    assert verdict(out[3]) == ("REJ", "R-WDG-01"), out[3]
    assert field(out[3], "hb") == "-1"
    assert field(out[3], "msg") == "no heartbeat from the planner; cannot resume"
    assert "mode=HOLD" in out[4]


def test_resume_heartbeat_age_boundary(gate: Gate) -> None:
    ok = resume_at(gate, 1300, "1000")      # 300 ms old: still fresh
    stale = resume_at(gate, 1301, "1000")   # 301 ms old: stale
    assert ok[3].startswith("OK ") and "mode=ARMED" in ok[4]
    assert verdict(stale[3]) == ("REJ", "R-WDG-01")
    assert field(stale[3], "hb") == "301" and field(stale[3], "lim") == "300"
    assert "mode=HOLD" in stale[4]


def test_hb_refreshes_the_heartbeat(gate: Gate) -> None:
    out = gate.run([f"@state j={HOME} seq=0 tokens=5 ms=0 hb=-1 mode=HOLD", "@now 5000",
                    "HB seq=1", "@path admin", "@now 5250", "RESUME", "@dump"])
    assert out[2].startswith("OK ")
    assert out[5].startswith("OK ")
    assert "hb=5000" in out[6] and "mode=ARMED" in out[6]


def test_refused_hb_does_not_refresh(gate: Gate) -> None:
    out = gate.run([f"@state j={HOME} seq=5 tokens=5 ms=0 hb=-1 mode=HOLD", "HB seq=5", "@dump"])
    assert verdict(out[1]) == ("REJ", "R-SEQ-01")
    assert "hb=-1" in out[2]


def test_fault_is_reported_before_heartbeat(gate: Gate) -> None:
    out = gate.run([f"@state j={HOME} seq=0 tokens=5 ms=0 hb=-1 mode=FAULT", "@path admin",
                    "RESUME"])
    assert verdict(out[2]) == ("REJ", "R-WDG-02")


def test_estop_needs_no_heartbeat(gate: Gate) -> None:
    out = gate.run([f"@state j={HOME} seq=0 tokens=5 ms=0 hb=-1 mode=ARMED", "@path admin",
                    "ESTOP", "@dump"])
    assert out[2].startswith("OK ") and "mode=HOLD" in out[3]


# ---------------------------------------------------------------- S4 hazards (D-62)

def test_heat_zone_only_refuses_when_on(gate: Gate) -> None:
    line = "MOVE seq=1 j=-150.0,20.0,-80.0,-20.0 t=3000"
    base = "j=-90,30,-60,0 seq=0 tokens=5 ms=0 mode=ARMED"
    assert verdict(gate.run(["@state " + base, line])[1])[0] == "OK"
    out = gate.run(["@state " + base + " zone=kettle temp=68", line])[1]
    assert verdict(out) == ("REJ", "R-HEAT-01") and "temp=68.0 max=50.0" in out


def test_resume_waits_for_trusted_sensors(gate: Gate) -> None:
    st = "j=-90,30,-60,0 seq=0 tokens=5 ms=0 hb=0 mode=HOLD"
    assert verdict(gate.run(["@state " + st + " sns=bad", "@path admin", "RESUME"])[-1]) == ("REJ", "R-SNS-01")
