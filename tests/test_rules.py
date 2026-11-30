"""Rule unit tests and offline attack cases, run against validate.c via vcheck."""
from __future__ import annotations

import random

import pytest

from conftest import Gate, field, load_attacks

ARMED = "j=0,30,-60,0 seq=0 tokens=5 ms=0 mode=ARMED"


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
