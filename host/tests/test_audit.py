"""host/bridle_host/audit.py: chain checks and the three /api/audit routes (U-21 step C, D-74)."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bridle_host import audit
from bridle_host.app import create_app
from bridle_host.bridge.ws import Hub
from bridle_host.config import Config
from test_ws import FakeLink, FakePaneld

ROOT = Path(__file__).resolve().parents[2]
STATE = "in=0,0,0,0,0,0,10,0,0,0,0"


def rec(ms: int, line: str, verdict: str = "OK", rule: str = "-", label: str = "cmd") -> str:
    return f"{ms} {label} {verdict} {rule} {STATE} len={len(line)} | {line} | {'OK' if verdict == 'OK' else 'REJ rule=' + rule}"


def chained(records: list[str], prev: str = audit.ZERO) -> list[str]:
    """What log.c writes: h= goes before the first ' | '."""
    out = []
    for r in records:
        first = r.find(" | ")
        h = audit.chain_next(prev, r)
        out.append(r[:first] + f" h={h}" + r[first:])
        prev = h
    return out


def good(n: int = 12) -> list[str]:
    lines = [rec(1000 + 100 * i, f"HB seq={i}" if i % 3 else f"MOVE seq={i} j=0,0,0,0 t=1000") for i in range(n)]
    if n > 5:
        lines[5] = rec(1500, "MOVE seq=5 j=0,0,0,200 t=1000", "REJ", "R-JL-01")
    return chained(lines)


def check(lines: list[str], extra: list[str] | None = None) -> audit.Result:
    return audit.verify([("gate.log", "\n".join(lines) + "\n")] + ([("x", "\n".join(extra) + "\n")] if extra else []))


def test_good_chain_is_verified_and_anchored() -> None:
    r = check(good())
    assert r.verified and r.anchored and not r.breaks
    s = audit.summarise(r)
    assert s["records"] == 12 and s["checked"] == 12 and s["refused"] == 1 and s["latest_hash"] == r.rows[-1].hash


def test_one_flipped_byte_breaks_at_that_record_only() -> None:
    lines = good()
    lines[6] = lines[6].replace("t=1000", "t=1001") if "t=1000" in lines[6] else lines[6].replace("seq=6", "seq=7")
    r = check(lines)
    assert [b["n"] for b in r.breaks] == [7] and not r.verified


def test_a_deleted_record_is_seen_at_the_next_one() -> None:
    lines = good()
    del lines[4]
    assert check(lines).breaks[0]["n"] == 5


def test_an_inserted_record_is_seen() -> None:
    lines = good()
    forged = chained([rec(1450, "STOP")], audit.ZERO)[0]
    lines.insert(3, forged)
    assert check(lines).breaks[0]["n"] == 4


def test_an_inserted_record_with_a_copied_hash_is_seen() -> None:
    lines = good()
    lines.insert(3, lines[2])
    assert check(lines).breaks[0]["n"] == 4


def test_rotation_continuity_across_two_files() -> None:
    lines = good(20)
    r = check(lines[:10], lines[10:])
    assert r.verified and r.anchored
    r2 = audit.verify([("gate.log", "\n".join(lines[10:]) + "\n")])     # only the newer file
    assert r2.verified and not r2.anchored and "middle of a chain" in r2.note
    r3 = check(lines[:10], lines[11:])                                  # a record missing across the gap
    assert r3.breaks and r3.breaks[0]["n"] == 11


def test_a_restart_break_marker_is_visible_not_hidden() -> None:
    a = good(5)
    marker = chained(["0 chain OK - | chain-start | no hash found at the end of the log"], audit.ZERO)
    b = chained([rec(9000, "HB seq=1")], marker[0].split(" h=")[1][:64])
    r = check(a + marker + b)
    assert r.verified and r.markers == [6]
    assert r.rows[5].status == "marker" and r.rows[5].kind == "chain-start"
    assert audit.summarise(r)["markers"] == [6]


def test_old_records_before_the_chain_are_not_a_break() -> None:
    old = [rec(100, "HB seq=1"), rec(200, "HB seq=2")]
    r = check(old + good(4))
    assert not r.breaks and r.rows[0].status == "before_chain"
    assert audit.summarise(r)["before_chain"] == 2
    assert not check(old).verified          # nothing hashed: not "Verified"


def test_a_record_without_a_hash_inside_the_chain_is_a_break() -> None:
    lines = good()
    lines[7] = rec(1700, "HB seq=7")
    assert check(lines).breaks[0]["n"] == 8


def test_a_garbage_line_is_reported_not_a_crash() -> None:
    lines = good()
    lines.insert(4, "\x00\x01 garbage")
    r = check(lines)
    assert r.breaks[0]["n"] == 5 and r.rows[4].kind == "bad"


def test_escapes_and_plan_records_and_hold_mode() -> None:
    assert audit.unescape(r"a\\b\x01\x7F") == "a\\b\x01\x7f"
    plan = chained([rec(10, "PLAN MOVE seq=1 j=0,0,0,0 t=1000", label="plan")])
    r = check(plan)
    assert r.rows[0].kind == "plan" and audit.summarise(r)["plans"] == 1 and audit.summarise(r)["decisions"] == 0
    row = audit.parse_record(1, "f", "5 cmd REJ R-HEAT-01 in=0,0,0,0,0,0,10,0,0,0,1 len=2 | HB | REJ")
    assert row.mode == "HOLD"


def test_the_c_code_and_python_agree(tmp_path: Path) -> None:
    exe = tmp_path / "logwrite"
    subprocess.run(["gcc", "-std=c11", "-O2", "-D_DEFAULT_SOURCE", f'-DLOG_DIR="{tmp_path}"', f'-DLOG_DIR_PARENT="{tmp_path}"',
                    "-iquote", "src/common", "-iquote", "src/armgate", "src/armgate/log.c",
                    *map(str, sorted((ROOT / "src/common").glob("*.c"))), "tests/harness/logwrite.c", "-lm", "-lpthread",
                    "-o", str(exe)], cwd=ROOT, check=True)
    subprocess.run([str(exe), "60"], check=True)
    subprocess.run([str(exe), "30", "99000"], check=True)
    view = audit.AuditStore(tmp_path).view()
    s = view["summary"]
    assert s["verified"] and s["anchored"] and s["records"] == 90 and s["plans"] == 3, s


# ---- the routes ----
CFG = Config(planner="mock", llm_key="", llm_model="", llm_budget_usd=2.0, qnx_host="x", aiproxy_port=1,
             paneld_port=2, host_port=0)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = audit.AuditStore(tmp_path)
    monkeypatch.setattr("bridle_host.app.AuditStore", lambda: store)
    link = FakeLink()
    app = create_app(Hub(CFG, aiproxy=link, paneld=FakePaneld(link), heartbeat=False))  # type: ignore[arg-type]
    with TestClient(app) as c:
        c.store, c.dir = store, tmp_path          # type: ignore[attr-defined]
        yield c


def test_api_with_no_copy_says_so(client) -> None:
    assert client.get("/api/audit").json() == {"available": False}
    assert client.post("/api/audit/replay").json()["available"] is False


def test_api_audit_lists_rows_without_heartbeats_and_pages(client) -> None:
    (client.dir / "gate.log").write_text("\n".join(good(40)) + "\n")
    (client.dir / "fetched_at").write_text("2026-12-08T10:00:00Z\n")
    j = client.get("/api/audit?limit=5").json()
    assert j["available"] and j["fetched_at"] == "2026-12-08T10:00:00Z"
    assert j["summary"]["verified"] and j["summary"]["records"] == 40 and j["summary"]["heartbeats"] > 0
    assert len(j["rows"]) == 5 and all(not r["heartbeat"] for r in j["rows"]) and j["older"] > 0
    older = client.get(f"/api/audit?limit=5&before={j['rows'][0]['n']}").json()
    assert older["rows"][-1]["n"] < j["rows"][0]["n"]
    (client.dir / "gate.log").write_text("\n".join(good(40)).replace("seq=2 ", "seq=3 ", 1) + "\n")
    assert client.get("/api/audit").json()["summary"]["first_break"] == 3


def test_api_refresh_reports_a_failed_copy_plainly(client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audit, "FETCH", client.dir / "missing.sh")
    j = client.post("/api/audit/refresh").json()
    assert j["ok"] is False and "missing" in j["error"]


def test_api_replay_counts_identical(client) -> None:
    (client.dir / "gate.log").write_text("\n".join(good(4)) + "\n")
    j = client.post("/api/audit/replay").json()
    assert j["available"] is True and "identical" in j and "different" in j


def test_api_replay_says_when_gcc_is_missing(client, monkeypatch: pytest.MonkeyPatch) -> None:
    (client.dir / "gate.log").write_text("\n".join(good(4)) + "\n")
    monkeypatch.setattr(audit.shutil, "which", lambda _n: None)
    j = client.post("/api/audit/replay").json()
    assert j["available"] is False and "gcc" in j["reason"]
