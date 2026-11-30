#!/usr/bin/env bash
# Deploy QNX programs to the VM. Order per program: slay, scp, start (CLAUDE.md Rule 4).
# Usage: scripts/deploy.sh armgate armsim ...
# Starts each program as root for now. Per-program users arrive with T-2.3.
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"

if [ "$#" -eq 0 ]; then
    echo "usage: scripts/deploy.sh <prog> [prog ...]" >&2
    exit 2
fi

REMOTE_DIR=/opt/bridle
TARGET="root@$QNX_HOST"

ssh "${SSH_OPTS[@]}" "$TARGET" "mkdir -p $REMOTE_DIR"

for prog in "$@"; do
    bin="build/qnx/$prog"
    if [ ! -f "$bin" ]; then
        echo "error: $bin missing. Run scripts/build.sh $prog first." >&2
        exit 1
    fi
    echo "slay  $prog"
    ssh "${SSH_OPTS[@]}" "$TARGET" "slay -f $prog" >/dev/null 2>&1 || true
    echo "scp   $prog"
    scp "${SCP_OPTS[@]}" "$bin" "$TARGET:$REMOTE_DIR/"
    echo "start $prog"
    ssh "${SSH_OPTS[@]}" "$TARGET" "cd $REMOTE_DIR && nohup ./$prog >/tmp/$prog.log 2>&1 </dev/null &"
done

echo "deploy.sh: started $*"
