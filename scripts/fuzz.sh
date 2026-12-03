#!/usr/bin/env bash
# Fuzz the gate core on Linux (T-6.1, S1; context/4 section 9). Builds fuzz/fuzz_validate.c
# with libFuzzer, ASan and UBSan, seeds it with every line in tests/attacks.yaml
# (fuzz/seeds), and runs for the given seconds (default 600). The working corpus in
# fuzz/corpus is local only. Prints libFuzzer's own final stats: the real input count.
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"
SECS="${1:-600}"
mkdir -p build/host fuzz/corpus
clang -g -O1 -fsanitize=fuzzer,address,undefined -fno-sanitize-recover=undefined -Wall -Wextra -Werror \
    -iquote src/common fuzz/fuzz_validate.c src/common/validate.c src/common/fk.c -lm -o build/host/fuzz
echo "fuzz.sh: $(clang --version | head -1); running ${SECS} s"
build/host/fuzz -max_total_time="$SECS" -print_final_stats=1 -artifact_prefix=build/host/ \
    fuzz/corpus fuzz/seeds 2>&1 | grep -E "^(Done|stat::|==|SUMMARY|INFO: Running|INFO: seed)" || true
crashes=$(find build/host -maxdepth 1 \( -name "crash-*" -o -name "leak-*" -o -name "timeout-*" -o -name "oom-*" \) | wc -l)
echo "fuzz.sh: crash, leak and timeout files: $crashes"
[ "$crashes" -eq 0 ]
