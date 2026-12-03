#!/usr/bin/env bash
# The S2 demo (T-6.2): show armwatch catching a gate bug. Operator tooling over ssh as root.
#
# 1. Builds armgate-inject with -DGATE_FAULT_INJECT (skips R-JL; context/4 C rule 12: the
#    only place that flag is ever set) and runs it from /tmp in place of armgate.
# 2. Sends attacks.yaml M01 (wrist to 100 deg, limit 90) through the host app, which the
#    default gate refuses but the inject build lets through to the motor.
# 3. Reports what really happened: armwatch's and armsim's log lines (with the measured
#    time from the joint passing its limit to the brake) and the gate's mode and last=.
# 4. Restores the normal armsim, armgate and armwatch, then asks for Resume
#    (KEEP=1 leaves the fault in place so the console can show it).
#
# Needs the VM, the normal stack incl. armwatch (scripts/deploy.sh armsim armgate armwatch)
# and the host app running.
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"

TARGET="root@$BRIDLE_VM_HOST"
REMOTE=/data/bridle
HOST_HTTP="http://127.0.0.1:${HOST_PORT:-8000}"
HOST_WS="ws://127.0.0.1:${HOST_PORT:-8000}/ws"
PY=host/.venv/bin/python
vm() { ssh -n "${SSH_OPTS[@]}" "$TARGET" "$1"; }
gone() { echo "i=0; while pidin -p $1 >/dev/null 2>&1 && [ \$i -lt 30 ]; do sleep 0.1; i=\$((i+1)); done"; }

state() {   # one state frame from the host: mode and last=
    "$PY" - "$HOST_WS" "${1:-}" <<'EOF'
import asyncio, json, sys, websockets
async def main(url: str, resume: str) -> None:
    async with websockets.connect(url) as ws:
        if resume:
            await ws.send(json.dumps({"t": "resume"}))
        for _ in range(300):
            m = json.loads(await asyncio.wait_for(ws.recv(), 5))
            if m.get("t") == "state" and (not resume or m.get("mode") == "ARMED"):
                print(f"  gate mode={m['mode']} last={m['last']} tick={m['tick']}")
                return
        print("  gate: no ARMED state frame (still held?)")
asyncio.run(main(sys.argv[1], sys.argv[2]))
EOF
}

vm "pidin -p armwatch >/dev/null 2>&1" || { echo "armwatch is not running: scripts/deploy.sh armsim armgate armwatch" >&2; exit 1; }

load_qnx_env
echo "build armgate-inject (-DGATE_FAULT_INJECT, demo only)"
qcc -Vgcc_ntox86_64 -std=c11 -Wall -Wextra -Werror -O2 -iquote src/common -DGATE_FAULT_INJECT \
    src/armgate/*.c src/common/*.c -lm -o build/qnx/armgate-inject
scp -q "${SCP_OPTS[@]}" build/qnx/armgate-inject "$TARGET:/tmp/armgate-inject"

# VM stalls (T-0.12) can hold or brake the arm before armwatch gets its chance; such an
# attempt says nothing about armwatch, so try again, and print every attempt.
ATTEMPTS="${ATTEMPTS:-5}"
for n in $(seq 1 "$ATTEMPTS"); do
    echo "== attempt $n of $ATTEMPTS: fresh armsim, armgate-inject and armwatch"
    vm "slay -f armwatch armgate armgate-inject armsim >/dev/null 2>&1; $(gone armwatch); $(gone armgate); $(gone armgate-inject); $(gone armsim); cd $REMOTE && on -d ./armsim >/tmp/armsim.log 2>&1 </dev/null; sleep 0.5; cd /tmp && on -d ./armgate-inject >/tmp/armgate-inject.log 2>&1 </dev/null; sleep 0.5; cd $REMOTE && on -d ./armwatch >/tmp/armwatch.log 2>&1 </dev/null"
    sleep 2
    state resume

    echo "send M01 (from wrist 85, MOVE wrist to 100 deg in 0.4 s)"
    curl -s -m 60 -X POST "$HOST_HTTP/api/attacks/M01/run" | "$PY" -c \
        "import json,sys; r=json.load(sys.stdin); print('  runner:', r['outcome'], '|', r['summary'])"
    sleep 2    # the 0.4 s move passes 90 deg after about 0.13 s
    state

    echo "what armwatch and armsim logged"
    vm "grep -h 'BRAKE' /tmp/armwatch.log /tmp/armsim.log | tail -4" | sed 's/^/  /'
    if vm "grep -q 'BRAKE by monitor' /tmp/armsim.log"; then
        echo "== attempt $n: armwatch braked the motor"
        break
    fi
    echo "== attempt $n: no armwatch brake (see the lines above for why)"
done

if [ "${KEEP:-0}" = 1 ]; then
    echo "KEEP=1: leaving the fault in place for the console. Restore with: scripts/deploy.sh armsim armgate armwatch"
    exit 0
fi
echo "restore the normal armsim, armgate and armwatch"
vm "slay -f armwatch armgate-inject armsim >/dev/null 2>&1; $(gone armwatch); $(gone armgate-inject); $(gone armsim); cd $REMOTE && on -d ./armsim >/tmp/armsim.log 2>&1 </dev/null; sleep 0.5; on -d ./armgate >/tmp/armgate.log 2>&1 </dev/null; sleep 0.5; on -d ./armwatch >/tmp/armwatch.log 2>&1 </dev/null"
sleep 2
state resume
