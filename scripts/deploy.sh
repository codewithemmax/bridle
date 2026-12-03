#!/usr/bin/env bash
# Deploy QNX programs to the VM. Order per program: slay, scp, start (CLAUDE.md Rule 4).
# Usage: scripts/deploy.sh armgate armsim ...
# armgate and armsim start as root and drop to their own users themselves once
# their paths and high-priority threads exist (context/4 C rule 10). aiproxy and
# paneld never need root and start as their users (T-2.3, D-34, D-36).
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"

if [ "$#" -eq 0 ]; then
    echo "usage: scripts/deploy.sh <prog> [prog ...]" >&2
    exit 2
fi

REMOTE_DIR=/data/bridle   # / is the read-only boot image; /data is writable
TARGET="root@$BRIDLE_VM_HOST"

ssh "${SSH_OPTS[@]}" "$TARGET" "mkdir -p $REMOTE_DIR"

# aiproxy and paneld run under supervisor once it is deployed (S3, T-6.3): stop it first so
# it cannot restart the old binary, and start it again at the end instead of the two.
SUP_AFTER=0
for prog in "$@"; do
    case "$prog" in
        aiproxy|paneld|supervisor)
            if [ "$prog" = supervisor ] || ssh -n "${SSH_OPTS[@]}" "$TARGET" "[ -x $REMOTE_DIR/supervisor ]"; then
                SUP_AFTER=1
            fi ;;
    esac
done
if [ "$SUP_AFTER" = 1 ]; then
    echo "slay  supervisor (and its aiproxy and paneld)"
    ssh -n "${SSH_OPTS[@]}" "$TARGET" "slay -f supervisor >/dev/null 2>&1; sleep 0.3; slay -f aiproxy paneld >/dev/null 2>&1; i=0; while pidin -p supervisor >/dev/null 2>&1 && [ \$i -lt 30 ]; do sleep 0.1; i=\$((i+1)); done" || true
fi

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
    if [ "$SUP_AFTER" = 1 ] && { [ "$prog" = aiproxy ] || [ "$prog" = paneld ] || [ "$prog" = supervisor ]; }; then
        continue                                     # supervisor starts them below
    fi
    case "$prog" in
        aiproxy) how="on -d -u 2003:2003 -p 10" ;;   # planner
        paneld)  how="on -d -u 2004:2004 -p 15" ;;   # operator
        *)       how="on -d" ;;                      # drops privileges itself
    esac
    echo "start $prog ($how)"
    # on -d detaches the process so ssh returns at once
    ssh -n "${SSH_OPTS[@]}" "$TARGET" "cd $REMOTE_DIR && $how ./$prog >/tmp/$prog.log 2>&1 </dev/null"
done

if [ "$SUP_AFTER" = 1 ]; then
    echo "start supervisor (root, starts aiproxy and paneld as their users)"
    ssh -n "${SSH_OPTS[@]}" "$TARGET" "cd $REMOTE_DIR && on -d ./supervisor >/tmp/supervisor.log 2>&1 </dev/null"
fi
echo "deploy.sh: started $*"
