"""U-22 (D-75): the random-scenario cross-check, small and fixed so it runs in seconds.
The gate (validate.c) and armwatch's own checks (check.c) judge the same random moves in separate
translation units. Simulation only; "random, in this test", not exhaustive."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
N, SEED = 5000, 1
CC = ["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-iquote", "src/common", "-iquote", "src/armwatch",
      "-iquote", "tests/harness"]


@pytest.fixture(scope="module")
def exe(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("xc")
    objs = []
    for src in ("src/armwatch/check.c", "src/common/validate.c", "src/common/fk.c"):
        o = d / (Path(src).stem + ".o")
        subprocess.run([*CC, "-c", src, "-o", str(o)], cwd=ROOT, check=True)
        objs.append(str(o))
    out = d / "crosscheck"
    subprocess.run([*CC, "tests/harness/crosscheck.c", "tests/harness/xc_gate.c", "tests/harness/xc_watch.c", *objs,
                    "-lm", "-o", str(out)], cwd=ROOT, check=True)
    return out


def run(exe: Path, n: int, seed: int, tmp: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(exe), str(n), str(seed), "--quiet", "--save", str(tmp)], capture_output=True, text=True)


def counts(text: str) -> dict[str, int]:
    return {"accepted": int(re.search(r"gate accepted (\d+)", text).group(1)),  # type: ignore[union-attr]
            "breached": int(re.search(r"BREACHED: (\d+)", text).group(1))}      # type: ignore[union-attr]


def test_no_move_the_gate_accepts_is_one_armwatch_would_brake(exe: Path, tmp_path: Path) -> None:
    r = run(exe, N, SEED, tmp_path)
    assert r.returncode == 0, r.stdout[-2000:] + "\nsaved findings: " + str(sorted(p.name for p in tmp_path.iterdir()))
    c = counts(r.stdout)
    assert c["accepted"] > 1000 and c["breached"] == 0


def test_the_detector_is_alive(exe: Path, tmp_path: Path) -> None:
    """If armwatch's side never fired, zero findings would mean nothing: refused moves it would stop must exist."""
    out = run(exe, N, SEED, tmp_path).stdout
    both = dict(re.findall(r"both stop, gate rule (\S+)\s+(\d+)", out))
    assert int(both.get("R-ZONE-03", 0)) > 0, out      # a table-plane breach armwatch's formulation also sees
    assert int(both.get("R-JL-01", 0)) > 0, out        # a joint-limit breach
    assert "table plane, accepted moves:" in out


def test_same_seed_same_numbers(exe: Path, tmp_path: Path) -> None:
    a, b = run(exe, 800, 7, tmp_path), run(exe, 800, 7, tmp_path)
    assert a.stdout == b.stdout
    assert run(exe, 800, 8, tmp_path).stdout != a.stdout


def test_check_c_includes_only_limits_h_and_libc() -> None:
    """context/4 C rule 11: armwatch's checks never touch the gate's code."""
    for f in ("src/armwatch/check.c", "src/armwatch/check.h"):
        inc = re.findall(r'#include\s+[<"]([^>"]+)[>"]', (ROOT / f).read_text())
        assert set(inc) <= {"limits.h", "check.h", "math.h", "stdio.h", "stddef.h"}, (f, inc)
    main = (ROOT / "src/armwatch/main.c").read_text()
    assert "validate.h" not in main and "fk.h" not in main


def test_harness_translation_units_never_mix() -> None:
    def incs(f: str) -> set[str]:
        return set(re.findall(r'#include\s+"([^"]+)"', (ROOT / "tests/harness" / f).read_text()))
    gate, watch, driver = incs("xc_gate.c"), incs("xc_watch.c"), incs("crosscheck.c")
    assert "check.h" not in gate and not {"validate.h", "fk.h"} & watch
    assert not {"check.h", "validate.h", "fk.h"} & driver
