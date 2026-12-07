"""src/armgate/log.c on the host (U-21 step B, D-74): the chain it writes, rotation, restart."""
from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZERO = "0" * 64
H = re.compile(r" h=([0-9a-f]{64})(?= \| )")


def build_in(d: Path) -> Path:
    exe = d / "logwrite"
    subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-O2", "-D_DEFAULT_SOURCE",
                    f'-DLOG_DIR="{d}"', f'-DLOG_DIR_PARENT="{d}"', "-iquote", "src/common", "-iquote", "src/armgate",
                    "src/armgate/log.c", *map(str, sorted((ROOT / "src/common").glob("*.c"))),
                    "tests/harness/logwrite.c", "-lm", "-lpthread", "-o", str(exe)], cwd=ROOT, check=True)
    return exe


def check(lines: list[str], prev: str = ZERO) -> str:
    """Re-derive every h from the text; return the last one."""
    for n, line in enumerate(lines, 1):
        m = H.search(line)
        assert m, f"record {n} has no h="
        text = H.sub("", line, count=1)
        want = hashlib.sha256((prev + text).encode("latin-1")).hexdigest()
        assert m.group(1) == want, f"record {n}"
        prev = want
    return prev


def test_chain_is_written_and_continues_after_a_restart(tmp_path: Path) -> None:
    exe = build_in(tmp_path)
    subprocess.run([str(exe), "30"], check=True)
    subprocess.run([str(exe), "20", "9000"], check=True)   # a second run: reads the tail hash
    lines = (tmp_path / "gate.log").read_text("latin-1").splitlines()
    assert len(lines) == 50 and not any("chain-start" in x for x in lines)
    check(lines)


def test_old_records_at_the_tail_get_a_visible_break(tmp_path: Path) -> None:
    (tmp_path / "gate.log").write_text("5 cmd OK - in=1 len=2 | HB | OK\n")
    exe = build_in(tmp_path)
    subprocess.run([str(exe), "3"], check=True)
    lines = (tmp_path / "gate.log").read_text("latin-1").splitlines()
    assert "chain-start" in lines[1] and len(lines) == 5
    check(lines[1:])


def test_rotation_carries_the_last_hash_into_the_new_file(tmp_path: Path) -> None:
    exe = build_in(tmp_path)
    subprocess.run([str(exe), "30000"], check=True)     # over 4 MB: one rotation
    old = (tmp_path / "gate.log.1").read_text("latin-1").splitlines()
    new = (tmp_path / "gate.log").read_text("latin-1").splitlines()
    assert old and new
    check(new, prev=check(old))


def test_a_cut_last_line_is_a_break_not_a_crash(tmp_path: Path) -> None:
    exe = build_in(tmp_path)
    subprocess.run([str(exe), "5"], check=True)
    p = tmp_path / "gate.log"
    p.write_bytes(p.read_bytes()[:-20])                  # a torn last line
    subprocess.run([str(exe), "2"], check=True)
    assert "chain-start" in p.read_text("latin-1")
