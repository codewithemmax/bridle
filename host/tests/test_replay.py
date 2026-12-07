"""tools/replay.py: parsing gate.log records (D-26 + D-60) and replaying them (T-6.1)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("replay", Path(__file__).resolve().parents[2] / "tools" / "replay.py")
assert _spec and _spec.loader
rp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rp)

STATE = "in=-90,30,-60,0,0,10,5,1000,990,1,0"


def test_unescape_undoes_log_escaping() -> None:
    assert rp.unescape(r"MOVE a\\b \x01\x7F | x") == b"MOVE a\\b \x01\x7f | x"


def test_parse_splits_on_first_and_last_bar_so_a_bar_in_the_line_survives() -> None:
    rec = rp.parse(f'1000 cmd REJ R-FMT-01 {STATE} len=8 | MOVE | x | REJ seq=0 rule=R-FMT-01 msg="bad"')
    assert isinstance(rec, dict)
    assert rec["line"] == b"MOVE | x"


def test_records_that_cannot_be_replayed_are_named() -> None:
    assert rp.parse("1000 cmd OK - | HB seq=1 | OK seq=1") == "old format"
    assert rp.parse(f"1000 cmd OK - {STATE} len=99 | HB seq=1 | OK seq=1") == "cut"
    assert rp.parse("garbage") == "unreadable"


def test_replay_matches_validate_c_for_a_real_accept_and_a_real_refusal() -> None:
    lib = rp.build()
    ok = rp.parse(f"1000 cmd OK - {STATE} len=9 | HB seq=11 | OK seq=11 eta=0")
    assert isinstance(ok, dict)
    same, why = rp.replay(lib, ok)
    assert same, why
    rej = rp.parse(f'1000 cmd REJ R-SEQ-01 {STATE} len=8 | HB seq=3 | REJ seq=3 rule=R-SEQ-01 msg="x"')
    assert isinstance(rej, dict)
    same, _ = rp.replay(lib, rej)
    assert not same            # the msg text differs from validate.c's: replay must notice


def test_replay_runs_dry_run_records_through_gate_plan() -> None:
    lib = rp.build()
    line = "PLAN GRIP seq=11 f=1;GRIP seq=12 f=16"
    want = 'PLAN rej n=2 step=2 seq=12 rule=R-GRIP-01 req=16.0 lim=15.0 msg="grip too strong for a cup"'
    rec = rp.parse(f"1000 plan REJ R-GRIP-01 {STATE} len={len(line)} | {line} | {want}")
    assert isinstance(rec, dict) and rec["plan"]
    same, why = rp.replay(lib, rec)
    assert same, why
    bad = rp.parse(f"1000 plan OK - {STATE} len={len(line)} | {line} | PLAN ok n=2")
    assert isinstance(bad, dict)
    assert not rp.replay(lib, bad)[0]


def test_h_field_is_ignored_and_chain_start_is_its_own_kind() -> None:
    old = "1000 cmd OK - in=0,0,0,0,0,0,10,0,0,0,0 len=2 | HB | OK"
    h = "ab" * 32
    a, b = rp.parse(old.replace(" len=2", f" len=2 h={h}")), rp.parse(old)
    assert isinstance(a, dict) and isinstance(b, dict)
    assert {k: v for k, v in a.items() if k != "state"} == {k: v for k, v in b.items() if k != "state"}
    assert rp.parse(f"0 chain OK - h={h} | chain-start | why") == "chain-start"
    assert rp.parse(f"0 chain OK - h={h} | something else | why") != "chain-start"
