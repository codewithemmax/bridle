#!/usr/bin/env bash
# Random-scenario cross-check (U-22, D-75): the gate (validate.c) against armwatch's own checks
# (check.c). Host only, no QNX needed. Simulation only; "random, in this test", not exhaustive.
# usage: scripts/crosscheck.sh [N scenarios, default 100000] [seed, default 1]
# Findings (gate accepted, armwatch would brake) are saved to tests/regress/crosscheck-<n>.txt.
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"
N="${1:-100000}"
SEED="${2:-1}"
mkdir -p build/host tests/regress
cc=(gcc -std=c11 -Wall -Wextra -Werror -O2 -iquote src/common -iquote src/armwatch -iquote tests/harness)
# three translation units that never meet: the gate's, armwatch's, and the driver
"${cc[@]}" -c src/armwatch/check.c -o build/host/xc_check.o
"${cc[@]}" -c src/common/validate.c -o build/host/xc_validate.o
"${cc[@]}" -c src/common/fk.c -o build/host/xc_fk.o
"${cc[@]}" tests/harness/crosscheck.c tests/harness/xc_gate.c tests/harness/xc_watch.c \
    build/host/xc_check.o build/host/xc_validate.o build/host/xc_fk.o -lm -o build/host/crosscheck
echo "== build/host/crosscheck $N $SEED"
build/host/crosscheck "$N" "$SEED" --save tests/regress || rc=$?
exit "${rc:-0}"
