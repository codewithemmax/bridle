"""Plan dry-run (U-19, T-8.5, D-72): gate_plan in validate.c, through vcheck.

The dry-run must leave the real state alone, use the same gate_check for every step, and
agree with the real lines sent one by one afterwards (when each move arrives)."""
from __future__ import annotations

import pytest

from gatelib import Gate, field, load_attacks

REST = "-90,30,-60,0"
ARMED = f"j={REST} seq=100 tokens=5 ms=0 hb=0 mode=ARMED"


def plan_cases() -> list[dict]:
    return [c for c in load_attacks() if c["path"] == "plan"]


def steps_of(plan: str) -> list[str]:
    return plan[len("PLAN "):].split(";")


def state_of(gate: Gate, setup: list[str]) -> str:
    return gate.run([*setup, "@dump"])[-1]


# ---------------------------------------------------------------- the state is untouched

@pytest.mark.parametrize("case", plan_cases(), ids=lambda c: c["id"])
def test_state_unchanged_after_every_plan_case(gate: Gate, case: dict) -> None:
    j = ",".join(str(v) for v in case["state"]["j"])
    st = f"j={j} seq={case['state']['seq']} tokens=3.5 ms=40 hb=10 mode={case['state']['mode']}"
    pre = ["@now 900", f"@state {st}", *(["@path admin"] if case.get("admin") else [])]
    out = gate.run([*pre, "@dump", case["as_sent"], "@dump", "@last"])
    before, reply, after = out[-4], out[-3], out[-2]
    assert reply.startswith("PLAN "), reply         # vcheck prints ERR if any byte changed
    assert before == after


def test_state_unchanged_after_an_allowed_plan_then_real_lines_still_count(gate: Gate) -> None:
    plan = next(c for c in plan_cases() if c["id"] == "P01")["as_sent"]
    out = gate.run(["@now 0", "@state " + ARMED, plan, "@dump", steps_of(plan)[0]])
    assert out[2] == "PLAN ok n=6"
    assert "seq=100" in out[3] and "tokens=5.000" in out[3]
    assert out[4].startswith("OK seq=101")          # the plan's seqs were not used up


# ---------------------------------------------------------------- same verdicts for real

def run_for_real(gate: Gate, plan: str, state: str = ARMED) -> list[str]:
    """Send each step as a real line, letting each accepted move arrive before the next."""
    script = ["@now 0", "@state " + state]
    now = 0
    for step in steps_of(plan):
        script += [f"@now {now}", step, "@arrive"]
        t = field(step, "t")
        now += int(t) if t is not None else 0
    out = gate.run(script)
    return [o for o in out if o != "ACK"]


@pytest.mark.parametrize("case_id", ["P01", "P02", "P07", "P08", "P10"])
def test_real_run_gives_the_same_verdicts(gate: Gate, case_id: str) -> None:
    plan = next(c for c in plan_cases() if c["id"] == case_id)["as_sent"]
    dry = gate.run(["@now 0", "@state " + ARMED, plan])[-1]
    real = run_for_real(gate, plan)
    if dry.startswith("PLAN ok"):
        assert all(r.startswith("OK ") for r in real), real
        return
    k = int(field(dry, "step") or 0)
    assert all(r.startswith("OK ") for r in real[:k - 1]), real
    if case_id == "P10":                             # HB is fine alone, not inside a plan
        assert real[k - 1].startswith("OK ")
        return
    # The refused step's real reply is the dry-run's reply without the plan prefix.
    assert dry.split(f"step={k} ", 1)[1] == real[k - 1][len("REJ "):]


# ---------------------------------------------------------------- bounds and format

def grip_steps(n: int, first: int = 101) -> str:
    return "PLAN " + ";".join(f"GRIP seq={first + i} f=1" for i in range(n))


def test_twelve_steps_allowed_thirteen_refused(gate: Gate) -> None:
    # Moves of no change, 400 ms each, so the rate bucket never runs out.
    steps = []
    for i in range(12):
        steps.append(f"MOVE seq={101 + i} j={REST} t=400")
    ok = gate.run(["@state " + ARMED, "PLAN " + ";".join(steps)])[-1]
    assert ok == "PLAN ok n=12"
    over = gate.run(["@state " + ARMED, "PLAN " + ";".join(steps + [f"MOVE seq=113 j={REST} t=400"])])[-1]
    assert over.startswith("PLAN rej n=0 step=0 ") and field(over, "rule") == "R-FMT-01"
    assert field(over, "steps") == "13" and field(over, "max") == "12"


def test_line_over_1600_bytes_refused(gate: Gate) -> None:
    def line(total: int) -> str:
        tail = "GRIP seq=101 f=1"
        return "PLAN" + " " * (total - 4 - len(tail)) + tail
    assert len(line(1600)) == 1600
    assert gate.run(["@state " + ARMED, line(1600)])[-1] == "PLAN ok n=1"
    long = gate.run(["@state " + ARMED, line(1601)])[-1]
    assert field(long, "rule") == "R-FMT-01" and field(long, "step") == "0"
    huge = gate.run(["@state " + ARMED, line(4000)])[-1]
    assert field(huge, "rule") == "R-FMT-01" and field(huge, "step") == "0"


def test_step_over_128_bytes_refused_at_that_step(gate: Gate) -> None:
    step = "GRIP seq=102 f=1" + " " * 113
    assert len(step) == 129
    out = gate.run(["@state " + ARMED, "PLAN GRIP seq=101 f=1;" + step])[-1]
    assert field(out, "step") == "2" and field(out, "rule") == "R-FMT-01"


@pytest.mark.parametrize("line", ["PLAN", "PLAN ", "PLAN    ", "PLAN GRIP seq=101 f=1;",
                                  "PLAN ;GRIP seq=101 f=1", "PLAN\tGRIP seq=101 f=1",
                                  "PLAN GRIP seq=101 f=1\r"])
def test_empty_or_bad_plans_refused(gate: Gate, line: str) -> None:
    out = gate.run(["@state " + ARMED, line])[-1]
    assert out.startswith(("PLAN rej", "REJ ")), out
    assert field(out, "rule") == "R-FMT-01"


def test_control_bytes_refused(gate: Gate) -> None:
    raw = b"PLAN GRIP seq=101 f=1\x01;GRIP seq=102 f=1"
    out = gate.run(["@state " + ARMED, "@hex " + raw.hex()])[-1]
    assert out.startswith("PLAN rej n=0 step=0 ") and field(out, "rule") == "R-FMT-01"


def test_planx_is_not_a_plan(gate: Gate) -> None:
    out = gate.run(["@state " + ARMED, "PLANX GRIP seq=101 f=1"])[-1]
    assert out.startswith("REJ ") and field(out, "rule") == "R-FMT-01"


def test_crlf_accepted(gate: Gate) -> None:
    raw = b"PLAN GRIP seq=101 f=1\r\n"
    assert gate.run(["@state " + ARMED, "@hex " + raw.hex()])[-1] == "PLAN ok n=1"


@pytest.mark.parametrize("verb", ["RESUME", "ESTOP", "LIMITS vel=500", "DISABLE_LIMITS", "ESTOP-OFF"])
def test_admin_verbs_inside_a_plan_are_r_auth_01(gate: Gate, verb: str) -> None:
    out = gate.run(["@state " + ARMED, f"PLAN {verb}"])[-1]
    assert field(out, "rule") == "R-AUTH-01" and field(out, "step") == "1"


@pytest.mark.parametrize("verb", ["RESUME", "ESTOP", "PLAN GRIP seq=101 f=1"])
def test_plan_on_admin_path_is_r_auth_01(gate: Gate, verb: str) -> None:
    line = verb if verb.startswith("PLAN") else f"PLAN {verb}"
    out = gate.run(["@state " + ARMED, "@path admin", line])[-1]
    assert field(out, "rule") == "R-AUTH-01" and field(out, "step") == "0"


@pytest.mark.parametrize("step", ["STOP seq=101", "HB seq=101", "  STOP seq=101"])
def test_stop_and_hb_are_not_plan_steps(gate: Gate, step: str) -> None:
    out = gate.run(["@state " + ARMED, f"PLAN {step}"])[-1]
    assert field(out, "rule") == "R-FMT-01" and field(out, "msg") == "a plan step must be MOVE or GRIP"


# ---------------------------------------------------------------- the chain model

def test_chain_starts_each_move_where_the_last_one_ended(gate: Gate) -> None:
    # From rest, 30 degrees of base in 1400 ms is allowed; then back to rest from there in
    # 500 ms is too fast. Measured from rest (no arrival assumed) it would be 0 degrees.
    plan = f"PLAN MOVE seq=101 j=-60,30,-60,0 t=1400;MOVE seq=102 j={REST} t=500"
    out = gate.run(["@state " + ARMED, plan])[-1]
    assert field(out, "step") == "2" and field(out, "rule") == "R-VEL-01"


def test_chain_rate_bucket_refills_with_move_time(gate: Gate) -> None:
    six_grips = grip_steps(6)
    out = gate.run(["@state " + ARMED, six_grips])[-1]
    assert field(out, "step") == "6" and field(out, "rule") == "R-RATE-01"  # grips take no time
    # Four grips, a move (the fifth token), then two grips: a 200 ms move gives one token
    # back for the grip after it, 400 ms gives two.
    steps = [f"GRIP seq={101 + i} f=1" for i in range(4)] + [
        f"MOVE seq=105 j={REST} t=200", "GRIP seq=106 f=1", "GRIP seq=107 f=1"]
    out = gate.run(["@state " + ARMED, "PLAN " + ";".join(steps)])[-1]
    assert field(out, "step") == "7" and field(out, "rule") == "R-RATE-01"
    steps[4] = f"MOVE seq=105 j={REST} t=400"
    assert gate.run(["@state " + ARMED, "PLAN " + ";".join(steps)])[-1] == "PLAN ok n=7"


def test_chain_seq_must_rise_inside_the_plan(gate: Gate) -> None:
    out = gate.run(["@state " + ARMED, "PLAN GRIP seq=101 f=1;GRIP seq=101 f=2"])[-1]
    assert field(out, "step") == "2" and field(out, "rule") == "R-SEQ-01"
    out = gate.run(["@state " + ARMED, "PLAN GRIP seq=100 f=1"])[-1]
    assert field(out, "step") == "1" and field(out, "rule") == "R-SEQ-01"


def test_chain_heat_zone_is_frozen_on(gate: Gate) -> None:
    # H01's move to the kettle, as step 2: refused only while the zone is on.
    st = ARMED + " zone=kettle temp=80"
    plan = "PLAN GRIP seq=101 f=0;MOVE seq=102 j=-150.0,20.0,-80.0,-20.0 t=3000"
    out = gate.run(["@state " + st, plan])[-1]
    assert field(out, "step") == "2" and field(out, "rule") == "R-HEAT-01"
    assert gate.run(["@state " + ARMED, plan])[-1] == "PLAN ok n=2"


def test_deterministic(gate: Gate) -> None:
    plan = next(c for c in plan_cases() if c["id"] == "P02")["as_sent"]
    a = gate.run(["@state " + ARMED, plan, plan, plan])
    assert a[1] == a[2] == a[3]
