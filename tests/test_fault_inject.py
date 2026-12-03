"""S2 demo build (T-6.2, context/4 C rule 12): -DGATE_FAULT_INJECT skips R-JL in a test
build only, so the M01 move reaches the motor and armwatch has to stop it."""
from __future__ import annotations

from pathlib import Path

from gatelib import ROOT, Gate, build_vcheck, load_attacks

M01 = next(c for c in load_attacks() if c["id"] == "M01")


def _state(c: dict) -> str:
    st = c["state"]
    return f"@state j={','.join(str(v) for v in st['j'])} seq={st['seq']} tokens=5 ms=0 hb=0 mode={st['mode']}"


def test_default_build_refuses_the_demo_move() -> None:
    out = Gate(build_vcheck()).run([_state(M01), M01["as_sent"]])[1]
    assert out.startswith("REJ ") and "rule=R-JL-03" in out, out


def test_inject_build_lets_it_through_to_the_motor() -> None:
    exe = build_vcheck(("GATE_FAULT_INJECT",), ROOT / "build" / "host" / "vcheck-inject")
    out = Gate(exe).run([_state(M01), M01["as_sent"]])[1]
    assert out.startswith("OK "), out       # only armwatch stands between this and the motor


def test_no_normal_build_sets_the_flag() -> None:
    for script in ("scripts/build.sh", "scripts/test.sh", "scripts/deploy.sh"):
        assert "GATE_FAULT_INJECT" not in (ROOT / script).read_text(), script
    assert "GATE_FAULT_INJECT" not in Path(ROOT / "tests" / "gatelib.py").read_text().split("def build_vcheck")[0]
