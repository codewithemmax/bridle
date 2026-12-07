"""Audit: read a copy of gate.log, check its hash chain, summarise it (U-21, D-74).

The chain is tamper-EVIDENT, not tamper-proof. A changed, removed or inserted record in the
middle breaks it. Someone who can rewrite the file from that point on can recompute every hash
after it, and a cut tail cannot be seen unless the latest hash was noted down elsewhere.

Record (src/armgate/log.c):  <ms> <cmd|admin|plan> <OK|REJ> <rule|-> in=... len=N h=<64 hex> | line | reply
Marker:                      <ms> chain OK - h=<64 hex> | chain-start | <why>
h = SHA-256(previous h as 64 hex characters + the record text without " h=<hex>", no newline).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import config

ZERO = "0" * 64
AUDIT_DIR = config.REPO_ROOT / "traces" / "audit"
FETCH = config.REPO_ROOT / "scripts" / "fetch-gate-log.sh"
REPLAY = config.REPO_ROOT / "tools" / "replay.py"

_H = re.compile(r" h=([0-9a-f]{64})$")
_HEAD = re.compile(r"^(\d+) (cmd|admin|plan|chain) (OK|REJ) (\S+)(?: in=([^ ]*) len=(\d+))?$")
_MODES = {"0": "ARMED", "1": "HOLD", "2": "FAULT"}


def unescape(s: str) -> str:
    """Undo log.c's escaping (\\xNN and \\\\); kept as text, never executed."""
    out: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            if s[i + 1] == "\\":
                out.append("\\")
                i += 2
                continue
            if s[i + 1] == "x" and re.fullmatch(r"[0-9A-Fa-f]{2}", s[i + 2:i + 4]):
                out.append(chr(int(s[i + 2:i + 4], 16)))
                i += 4
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


@dataclass
class Row:
    n: int
    file: str
    kind: str                  # "decision" | "plan" | "chain-start" | "bad"
    ms: int = 0
    path: str = ""             # cmd | admin | plan
    verdict: str = ""          # OK | REJ
    rule: str = ""
    sent: str = ""
    reply: str = ""
    mode: str = ""
    j: list[float] | None = None   # the four joints the gate held when it decided (from in=)
    seq: int | None = None
    heartbeat: bool = False
    hash: str | None = None
    text: str = ""             # the record without its " h=<hex>", what the hash covers
    status: str = "before_chain"   # ok | before_chain | broken | marker
    why: str = ""

    def public(self) -> dict:
        return {"n": self.n, "kind": self.kind, "ms": self.ms, "path": self.path, "verdict": self.verdict,
                "rule": self.rule, "sent": self.sent, "reply": self.reply, "mode": self.mode, "j": self.j, "seq": self.seq,
                "heartbeat": self.heartbeat, "hash": self.hash, "status": self.status, "why": self.why}


def parse_record(n: int, fname: str, record: str) -> Row:
    record = record.rstrip("\r\n")
    first, last = record.find(" | "), record.rfind(" | ")
    if first < 0 or last == first:
        return Row(n, fname, "bad", why="not a log record", status="broken")
    head, line, reply = record[:first], record[first + 3:last], record[last + 3:]
    h = _H.search(head)
    digest = h.group(1) if h else None
    base = head[:h.start()] if h else head
    m = _HEAD.match(base)
    if not m:
        return Row(n, fname, "bad", why="head does not parse", status="broken", hash=digest)
    ms, label, verdict, rule, state, _len = m.groups()
    text = base + record[first:] if digest else record
    row = Row(n, fname, "decision", ms=int(ms), path=label, verdict=verdict, rule="" if rule == "-" else rule,
              hash=digest, text=text)
    if label == "chain":
        if line != "chain-start":
            return Row(n, fname, "bad", why="unknown chain record", status="broken", hash=digest)
        row.kind, row.sent, row.reply = "chain-start", line, reply
        return row
    row.sent = unescape(line)
    row.reply = reply
    row.kind = "plan" if label == "plan" else "decision"
    if state:
        vals = state.split(",")
        row.mode = _MODES.get(vals[10] if len(vals) > 10 else "", "")
        try:
            row.j = [float(v) for v in vals[:4]]
        except ValueError:
            row.j = None
    verb = row.sent.split(" ", 1)[0] if row.sent else ""
    row.heartbeat = verb == "HB" and label != "plan"
    sm = re.search(r"(?:^|\s)seq=(\d+)", row.sent)
    row.seq = int(sm.group(1)) if sm else None
    return row


def chain_next(prev: str, text: str) -> str:
    return hashlib.sha256((prev + text).encode("latin-1", "replace")).hexdigest()


@dataclass
class Result:
    rows: list[Row] = field(default_factory=list)
    breaks: list[dict] = field(default_factory=list)     # {"n", "why"}: the chain does not hold here
    markers: list[int] = field(default_factory=list)      # record numbers of chain-start markers
    anchored: bool = False        # the first hashed record chains from 64 zeros
    note: str = ""

    @property
    def verified(self) -> bool:
        return not self.breaks and any(r.hash for r in self.rows)


def verify(files: list[tuple[str, str]]) -> Result:
    """files = [(name, text)] oldest first. Rows are numbered across all of them."""
    res = Result()
    prev: str | None = None
    chained = False
    n = 0
    for fname, body in files:
        for record in body.split("\n"):
            if not record.strip():
                continue
            n += 1
            row = parse_record(n, fname, record)
            res.rows.append(row)
            if row.kind == "bad":
                res.breaks.append({"n": n, "why": row.why})
                continue
            if row.hash is None:
                if chained:
                    row.status, row.why = "broken", "no hash inside the chain"
                    res.breaks.append({"n": n, "why": row.why})
                continue                       # before the chain
            if row.kind == "chain-start":
                row.status = "marker"
                res.markers.append(n)
                prev = ZERO
            if prev is None:                   # first hashed record of what we hold
                if row.hash == chain_next(ZERO, row.text):
                    res.anchored = True
                    row.status = "ok"
                else:
                    row.status = "ok"
                    res.note = "Starts in the middle of a chain: the first record is not checked against an earlier file."
                prev, chained = row.hash, True
                continue
            want = chain_next(prev, row.text)
            if row.hash != want:
                row.status, row.why = "broken", "hash does not match the record and the one before it"
                res.breaks.append({"n": n, "why": row.why})
            elif row.status != "marker":
                row.status = "ok"
            prev, chained = row.hash, True     # carry on from what the file says, so one edit shows once
    return res


def summarise(res: Result) -> dict:
    rows = res.rows
    real = [r for r in rows if r.kind == "decision"]
    first_break = res.breaks[0]["n"] if res.breaks else None
    hashed = [r for r in rows if r.hash]
    return {
        "verified": res.verified,
        "first_break": first_break,
        "breaks": res.breaks[:20],
        "markers": res.markers,
        "records": len(rows),
        "checked": sum(1 for r in rows if r.status in ("ok", "marker")),
        "decisions": len(real),
        "heartbeats": sum(1 for r in real if r.heartbeat),
        "refused": sum(1 for r in real if r.verdict == "REJ" and not r.heartbeat),
        "plans": sum(1 for r in rows if r.kind == "plan"),
        "before_chain": sum(1 for r in rows if r.kind != "bad" and r.hash is None),
        "latest_hash": hashed[-1].hash if hashed else None,
        "anchored": res.anchored,
        "note": res.note,
        "first_ms": rows[0].ms if rows else 0,
        "last_ms": rows[-1].ms if rows else 0,
    }


class AuditStore:
    def __init__(self, directory: Path = AUDIT_DIR) -> None:
        self.dir = directory

    def files(self) -> list[tuple[str, str]]:
        out = []
        for name in ("gate.log.1", "gate.log"):
            p = self.dir / name
            if p.is_file():
                out.append((name, p.read_text(encoding="latin-1")))
        return out

    def fetched_at(self) -> str | None:
        p = self.dir / "fetched_at"
        return p.read_text().strip() if p.is_file() else None

    def view(self, limit: int = 200, before: int | None = None) -> dict:
        files = self.files()
        if not files:
            return {"available": False}
        res = verify(files)
        shown = [r for r in res.rows if not r.heartbeat and r.kind != "plan"]   # dry-runs are counted, not listed
        if before is not None:
            shown = [r for r in shown if r.n < before]
        older = max(0, len(shown) - limit)
        page = shown[-limit:]
        return {"available": True, "fetched_at": self.fetched_at(), "files": [f for f, _ in files],
                "summary": summarise(res), "rows": [r.public() for r in page], "older": older}

    async def refresh(self) -> dict:
        if not FETCH.is_file():
            return {"ok": False, "error": "scripts/fetch-gate-log.sh is missing"}
        try:
            proc = await asyncio.create_subprocess_exec(
                "bash", str(FETCH), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            out, _ = await asyncio.wait_for(proc.communicate(), 30)
        except asyncio.TimeoutError:
            proc.kill()
            return {"ok": False, "error": "The VM did not answer within 30 seconds."}
        text = out.decode("utf-8", "replace").strip().splitlines()
        if proc.returncode != 0:
            return {"ok": False, "error": (text[-1] if text else "copy failed")[:200]}
        return {"ok": True, "message": text[-1] if text else "copied"}

    async def replay(self) -> dict:
        files = self.files()
        if not files:
            return {"available": False, "reason": "There is no copy of the log yet."}
        if shutil.which("gcc") is None:
            return {"available": False, "reason": "gcc is not installed on this computer, so the replay cannot run."}
        tmp = self.dir / ".replay.tmp"
        tmp.write_text("".join(b if b.endswith("\n") else b + "\n" for _, b in files), encoding="latin-1")
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(REPLAY), "--json", str(tmp),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(proc.communicate(), 120)
        except asyncio.TimeoutError:
            proc.kill()
            return {"available": False, "reason": "The replay took longer than 2 minutes."}
        finally:
            tmp.unlink(missing_ok=True)
        try:
            data = json.loads(out.decode().strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"available": False, "reason": ("The replay did not run: " + err.decode("utf-8", "replace").strip()[-160:])}
        data["available"] = True
        data["at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return data
