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

REMOTE_DIR=/data/bridle   # / is the read-only boot image; /data is writable
TARGET="root@$QNX_HOST"

ssh "${SSH_OPTS[@]}" "$TARGET" "mkdir -p $REMOTE_DIR"

for prog in "$@"; do
    bin="build/qnx/$prog"
    if [ ! -f "$bin" ]; then
        echo "error: $bin missing. Run scripts/build.sh $prog first." >&2
        exit 1
    fi
    echo "slay  $prog"
    # slay returns before the process is gone; wait up to 3 s for it to exit.
    ssh -n "${SSH_OPTS[@]}" "$TARGET" "slay -f $prog >/dev/null 2>&1; i=0; while pidin -p $prog >/dev/null 2>&1 && [ \$i -lt 30 ]; do sleep 0.1; i=\$((i+1)); done" || true
    echo "scp   $prog"
    # copy beside it, then rename: never write into a binary that may still be mapped
    scp "${SCP_OPTS[@]}" "$bin" "$TARGET:$REMOTE_DIR/$prog.new"
    ssh -n "${SSH_OPTS[@]}" "$TARGET" "mv -f $REMOTE_DIR/$prog.new $REMOTE_DIR/$prog && chmod 755 $REMOTE_DIR/$prog"
    echo "start $prog"
    # on -d detaches the process so ssh returns at once
    ssh -n "${SSH_OPTS[@]}" "$TARGET" "cd $REMOTE_DIR && on -d ./$prog >/tmp/$prog.log 2>&1 </dev/null"
done

echo "deploy.sh: started $*"
