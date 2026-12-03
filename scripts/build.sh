#!/usr/bin/env bash
# Build every QNX program under src/ with qcc into build/qnx/<prog>.
# Usage: scripts/build.sh [prog ...]   (default: all programs that have sources)
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"

load_qnx_env

CFLAGS=(-Vgcc_ntox86_64 -std=c11 -Wall -Wextra -Werror -O2 -iquote src/common)
PROGS_ALL=(armgate armsim aiproxy paneld armwatch supervisor hog)

# Extra link flags per program (context/4 section 3).
libs_for() {
    case "$1" in
        aiproxy|paneld) echo "-lsocket" ;;
        *) echo "" ;;
    esac
}

# Programs that link the pure gate core. armwatch must not (context/4 rule 11).
uses_common() {
    case "$1" in
        armgate) return 0 ;;
        *) return 1 ;;
    esac
}

if [ "$#" -gt 0 ]; then PROGS=("$@"); else PROGS=("${PROGS_ALL[@]}"); fi

mkdir -p build/qnx
built=0
for prog in "${PROGS[@]}"; do
    shopt -s nullglob
    srcs=(src/"$prog"/*.c)
    shopt -u nullglob
    if [ "${#srcs[@]}" -eq 0 ]; then
        echo "skip  $prog (no sources yet)"
        continue
    fi
    if uses_common "$prog"; then
        shopt -s nullglob
        srcs+=(src/common/*.c)
        shopt -u nullglob
    fi
    # shellcheck disable=SC2046
    echo "qcc   $prog"
    qcc "${CFLAGS[@]}" "${srcs[@]}" -lm $(libs_for "$prog") -o "build/qnx/$prog"
    built=$((built + 1))
done

echo "build.sh: $built program(s) built"
