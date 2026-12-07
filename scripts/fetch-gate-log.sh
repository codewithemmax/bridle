#!/usr/bin/env bash
# Copy the gate's decision log from the VM to traces/audit/ (U-21, D-74). Read-only: scp only.
# gate.log.1 is optional (only exists after a rotation). Writes traces/audit/fetched_at (UTC).
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"
TARGET="root@$BRIDLE_VM_HOST"
SRC=/data/var/log/bridle
OUT=traces/audit
mkdir -p "$OUT"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
scp -q "${SCP_OPTS[@]}" "$TARGET:$SRC/gate.log" "$tmp/gate.log"
if scp -q "${SCP_OPTS[@]}" "$TARGET:$SRC/gate.log.1" "$tmp/gate.log.1" 2>/dev/null; then
    mv -f "$tmp/gate.log.1" "$OUT/gate.log.1"
else
    rm -f "$OUT/gate.log.1"
fi
mv -f "$tmp/gate.log" "$OUT/gate.log"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/fetched_at"
echo "fetched $(wc -l < "$OUT/gate.log") records from $TARGET"
