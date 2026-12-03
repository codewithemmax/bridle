"""Helpers for the gate tests: build vcheck with gcc (gate G1), drive it, read attacks.yaml."""
from __future__ import annotations

import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
COMMON = ROOT / "src" / "common"
VCHECK = ROOT / "build" / "host" / "vcheck"
ATTACKS = ROOT / "tests" / "attacks.yaml"


def build_vcheck(defines: tuple[str, ...] = (), out: Path = VCHECK) -> Path:
    """Same command as scripts/test.sh and context/4 section 3. defines (for example
    GATE_FAULT_INJECT for the S2 test) build a separate binary, never the default one."""
    out.parent.mkdir(parents=True, exist_ok=True)
    srcs = sorted(str(p) for p in COMMON.glob("*.c"))
    cmd = [
        "gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
        "-iquote", str(COMMON), *srcs, str(ROOT / "tests" / "harness" / "vcheck.c"),
        *(f"-D{d}" for d in defines), "-lm", "-o", str(out),
    ]
    subprocess.run(cmd, check=True)
    return out


class Gate:
    """Runs a script of lines through one vcheck process; one output line per input."""

    def __init__(self, exe: Path) -> None:
        self.exe = exe

    def run(self, lines: list[str]) -> list[str]:
        script = "".join(line + "\n" for line in lines)
        res = subprocess.run(
            [str(self.exe)], input=script.encode("latin-1"), capture_output=True,
            timeout=10, check=True,
        )
        out = res.stdout.decode("latin-1").splitlines()
        assert len(out) == len(lines), f"expected {len(lines)} lines, got {out!r}"
        return out

    def one(self, line: str, *, state: str = "", now: int = 0, path: str = "cmd") -> str:
        """Send one line from a given state and return the reply."""
        setup = [f"@path {path}", f"@now {now}"]
        if state:
            setup.append(f"@state {state}")
        return self.run([*setup, line])[-1]


def load_attacks() -> list[dict]:
    with ATTACKS.open() as f:
        return yaml.safe_load(f)


def field(reply: str, key: str) -> str | None:
    """Value of key=value in a reply line (msg is quoted and may contain spaces)."""
    if key == "msg":
        i = reply.find('msg="')
        return reply[i + 5: reply.rfind('"')] if i >= 0 else None
    for tok in reply.split():
        if tok.startswith(key + "="):
            return tok[len(key) + 1:]
    return None
