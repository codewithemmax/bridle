"""Rule unit tests and offline attack cases, run against validate.c via vcheck."""
from __future__ import annotations

import random

import pytest

from conftest import Gate, field, load_attacks

# Home pose for rule tests: yawed to her right, far from her head and the table.
HOME = "-90,30,-60,0"
ARMED = f"j={HOME} seq=0 tokens=5 ms=0 mode=ARMED"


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
    return f"j={j} seq={st['seq']} tokens=5 ms=0 mode={st['mode']}"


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

    out = gate.run(["@state " + _state_line(case["state"]), *lines])[1:]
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
