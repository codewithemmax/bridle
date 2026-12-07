"""U-23 (D-77): the sensor noise model under gcc, and IDEAL bit-identical to armsim before U-23.
Illustrative noise only; not a model of any specific sensor."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CC = ["gcc", "-std=c11", "-Wall", "-Wextra", "-O2", "-D_DEFAULT_SOURCE"]
PRE_U23 = "8302bec"      # the last commit before sensor_model.c (sensors.c as it was)

STUB = r'''
#include <stdio.h>
#include <string.h>
#include "armsim.h"
static uint64_t g_ns;
uint64_t armsim_now_ns(void) { return g_ns; }
int main(void)
{
    static armsim_t m;
    memset(&m, 0, sizeof(m));
    g_ns = 1000000000ull;
    armsim_sensors_init(&m);
    const char *ctl[] = {"KETTLE temp=68", "FREEZE sensor=temp", "UNFREEZE sensor=temp", "KETTLE temp=21"};
    for (int i = 0; i < 30000; i++) {
        g_ns += 10000000ull + (uint64_t)(i % 7) * 13000ull;
        for (int k = 0; k < 4; k++) m.pos[k] = (float)((i * (k + 3)) % 200) * 0.5f - 50.0f;
        if (i % 5000 == 1000) (void)armsim_simctl(&m, ctl[(i / 5000) % 4]);
        armsim_sensors_update(&m);
        unsigned a, b;
        memcpy(&a, &m.temp_c, 4); memcpy(&b, &m.dist_cm, 4);
        printf("%08x %08x %u %u\n", a, b, m.temp_seq, m.dist_seq);
    }
    return 0;
}
'''


def test_model_unit_tests_pass(tmp_path: Path) -> None:
    exe = tmp_path / "smt"
    subprocess.run([*CC, "-Werror", "-iquote", "src/armsim", "tests/harness/sensor_model_test.c",
                    "src/armsim/sensor_model.c", "-lm", "-o", str(exe)], cwd=ROOT, check=True)
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0 and "all passed" in r.stdout, r.stdout


def _run(src_dir: Path, tmp: Path, name: str, extra: list[str]) -> str:
    stub = tmp / f"{name}_stub.c"
    stub.write_text(STUB)
    exe = tmp / name
    subprocess.run([*CC, "-iquote", str(src_dir), "-iquote", str(ROOT / "src/common"), str(stub),
                    str(src_dir / "sensors.c"), *extra, "-lm", "-o", str(exe)], check=True)
    return subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout


def test_ideal_is_bit_identical_to_armsim_before_u23(tmp_path: Path) -> None:
    old = tmp_path / "old"
    old.mkdir()
    for f in ("sensors.c", "armsim.h"):
        r = subprocess.run(["git", "show", f"{PRE_U23}:src/armsim/{f}"], cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            pytest.skip("pre-U-23 sources not in this clone's history")
        (old / f).write_text(r.stdout)
    before = _run(old, tmp_path, "old_exe", [])
    after = _run(ROOT / "src/armsim", tmp_path, "new_exe", [str(ROOT / "src/armsim/sensor_model.c")])
    assert len(before.splitlines()) == 30000
    assert before == after          # every temperature and distance reading, bit for bit, and the counters


def test_simnoise_is_root_only_and_never_reached_by_paneld() -> None:
    rm = (ROOT / "src/armsim/resmgr.c").read_text()
    assert 'attach_one(dpp, "/dev/simnoise", DEV_SIMNOISE, 0600, 0,' in rm
    assert "/dev/simnoise" not in (ROOT / "src/paneld/main.c").read_text()
    host = "".join(p.read_text() for p in (ROOT / "host/bridle_host").rglob("*.py"))
    assert "simnoise" not in host and "SENSORS profile" not in host


def test_realistic_does_change_the_readings(tmp_path: Path) -> None:
    """The comparison above can fail: the same run with REALISTIC on differs."""
    stub = tmp_path / "r_stub.c"
    stub.write_text(STUB.replace("armsim_sensors_init(&m);", 'armsim_sensors_init(&m); (void)armsim_simnoise(&m, "SENSORS profile=realistic");'))
    exe = tmp_path / "r_exe"
    src = ROOT / "src/armsim"
    subprocess.run([*CC, "-iquote", str(src), "-iquote", str(ROOT / "src/common"), str(stub), str(src / "sensors.c"),
                    str(src / "sensor_model.c"), "-lm", "-o", str(exe)], check=True)
    real = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout
    ideal = _run(src, tmp_path, "i_exe", [str(src / "sensor_model.c")])
    diff = sum(a != b for a, b in zip(real.splitlines(), ideal.splitlines()))
    assert diff > 29000
