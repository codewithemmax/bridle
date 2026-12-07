#!/usr/bin/env bash
# Run all host-side tests: host C build, pytest, bun test.
# Parts with no sources yet print SKIPPED and do not fail the run.
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"

ran=0

# 1. Host C build of the pure gate core (G1)
if [ -f src/common/validate.c ] && [ -f tests/harness/vcheck.c ]; then
    mkdir -p build/host
    shopt -s nullglob
    srcs=(src/common/*.c)
    shopt -u nullglob
    echo "== gcc vcheck"
    gcc -std=c11 -Wall -Wextra -Werror -O2 -iquote src/common "${srcs[@]}" tests/harness/vcheck.c -lm -o build/host/vcheck
    ran=$((ran + 1))
else
    echo "SKIPPED gcc vcheck (src/common/validate.c or tests/harness/vcheck.c not written yet)"
fi

# 1b. SHA-256 (NIST vectors) and the log hash chain (U-21)
if [ -f tests/harness/chain_test.c ]; then
    mkdir -p build/host
    echo "== gcc chain_test"
    gcc -std=c11 -Wall -Wextra -Werror -O2 -iquote src/common src/common/sha256.c src/common/chain.c tests/harness/chain_test.c -o build/host/chain_test
    build/host/chain_test
    ran=$((ran + 1))
fi

# 1b'. the gate's median-of-3 sensor filter (U-25, D-78)
if [ -f tests/harness/median3_test.c ]; then
    echo "== gcc median3_test"
    gcc -std=c11 -Wall -Wextra -Werror -O2 -iquote src/common tests/harness/median3_test.c src/common/median3.c -lm -o build/host/median3_test
    build/host/median3_test | tail -1
    ran=$((ran + 1))
fi

# 1c. the illustrative sensor noise model (U-23); the bit-identical check runs in pytest
if [ -f tests/harness/sensor_model_test.c ]; then
    echo "== gcc sensor_model_test"
    gcc -std=c11 -Wall -Wextra -Werror -O2 -iquote src/armsim tests/harness/sensor_model_test.c src/armsim/sensor_model.c -lm -o build/host/sensor_model_test
    build/host/sensor_model_test | tail -1
    ran=$((ran + 1))
fi

# 2. pytest (G2, G6)
py_dirs=()
for d in tests host/tests; do
    if compgen -G "$d/test_*.py" >/dev/null; then py_dirs+=("$d"); fi
done
if [ "${#py_dirs[@]}" -gt 0 ]; then
    if [ ! -x host/.venv/bin/pytest ]; then
        echo "error: host/.venv/bin/pytest missing. Create the venv: python3 -m venv host/.venv" >&2
        exit 1
    fi
    # web/src/generated is ignored by git: write it first, so a clean clone passes (D-73)
    host/.venv/bin/python tools/gen_web_data.py
    echo "== pytest ${py_dirs[*]}"
    host/.venv/bin/pytest -q "${py_dirs[@]}"
    ran=$((ran + 1))
else
    echo "SKIPPED pytest (no test_*.py in tests/ or host/tests/ yet)"
fi

# 3. Web tests (G7)
if [ -f web/package.json ]; then
    echo "== bun test"
    (cd web && bun run test)
    ran=$((ran + 1))
else
    echo "SKIPPED bun test (web/package.json not created yet)"
fi

echo "test.sh: $ran suite(s) ran, all passed"
