#!/usr/bin/env bash
# Record the Timing traces (T-5.3, D-57, D-58). Operator tooling: runs over ssh as root,
# never from the browser or the host app (D-43).
#
# Usage: scripts/trace.sh [--runs N] [--secs S] [scenario ...]
#   scenarios: idle hogs aikill p10   (default: all four, 3 runs each, 20 s each)
#   idle    the normal stack, nothing else running
#   hogs    two CPU hogs at priority 62 for the whole trace (attacks.yaml F02)
#   aikill  aiproxy slain halfway through, then restarted
#   p10     a trace-only armgate built at priority 10 (D-57) with the same two hogs;
#           the normal armsim and armgate are restored afterwards
#
# Needs: the VM up, the stack deployed (scripts/deploy.sh), and the host app running
# (it sends heartbeats and Resume goes through it to paneld and /dev/arm/admin).
# Writes traces/raw/<scenario>-<n>.kev and .json, then runs tools/trace_parse.py.
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"

RUNS=3
SECS=20
SCENARIOS=()
while [ "$#" -gt 0 ]; do
    case "$1" in
        --runs) RUNS="$2"; shift 2 ;;
        --secs) SECS="$2"; shift 2 ;;
        idle|hogs|aikill|p10) SCENARIOS+=("$1"); shift ;;
        *) echo "usage: scripts/trace.sh [--runs N] [--secs S] [idle|hogs|aikill|p10 ...]" >&2; exit 2 ;;
    esac
done
[ "${#SCENARIOS[@]}" -gt 0 ] || SCENARIOS=(idle hogs aikill p10)

TARGET="root@$BRIDLE_VM_HOST"
REMOTE=/data/bridle
RAW=traces/raw
HOST_URL="ws://127.0.0.1:${HOST_PORT:-8000}/ws"
PY=host/.venv/bin/python
# Only the user class: tick start 100, tick end 101, decision 102 (src/armgate/trace.c).
TL="tracelogger -s $SECS -F 1 -F 2 -F 3 -F 4 -F 6 -F 7 -f /tmp/trace.kev"
mkdir -p "$RAW"

vm() { ssh -n "${SSH_OPTS[@]}" "$TARGET" "$1"; }

# Ask the host app for Resume (paneld -> /dev/arm/admin) and wait until the gate is ARMED.
resume() {
    "$PY" - "$HOST_URL" <<'EOF'
import asyncio, json, sys, websockets
async def main(url: str) -> int:
    for attempt in range(3):
        try:
            async with websockets.connect(url) as ws:
                await ws.send(json.dumps({"t": "resume"}))
                for _ in range(300):
                    msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
                    if msg.get("t") == "state" and msg.get("mode") == "ARMED":
                        print(f"  armed at tick {msg['tick']}")
                        return 0
        except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
            pass
        await asyncio.sleep(2)
    print("  warning: the gate did not report ARMED", file=sys.stderr)
    return 1
sys.exit(asyncio.run(main(sys.argv[1])))
EOF
}

# Wait for a program to be gone after slay (slay returns before it exits).
gone() { echo "i=0; while pidin -p $1 >/dev/null 2>&1 && [ \$i -lt 30 ]; do sleep 0.1; i=\$((i+1)); done"; }

restart_gate() {   # the normal armsim and armgate, armsim first (deploy order)
    vm "slay -f armgate armgate-p10 armsim >/dev/null 2>&1; $(gone armgate); $(gone armgate-p10); $(gone armsim); cd $REMOTE && on -d ./armsim >/tmp/armsim.log 2>&1 </dev/null; sleep 0.5; on -d ./armgate >/tmp/armgate.log 2>&1 </dev/null"
    sleep 2
}

hogs_and_trace() {
    # The shell runs at 63, above the hogs, so it can start tracelogger and wait; the hogs
    # stop themselves after SECS + 1 s because nothing below 62 runs while they spin.
    vm "on -p 63 sh -c 'on -p 62 /tmp/hog $((SECS + 1)) & on -p 62 /tmp/hog $((SECS + 1)) & $TL >/dev/null 2>&1; wait'"
}

record() {   # scenario n prio load
    local id="$1-$2"
    scp -q "${SCP_OPTS[@]}" "$TARGET:/tmp/trace.kev" "$RAW/$id.kev"
    cat > "$RAW/$id.json" <<EOF
{"id": "$id", "scenario": "$1", "n": $2, "gate_prio": $3, "load": "$4", "secs": $SECS,
 "at": "$(date +%Y-%m-%dT%H:%M:%S)", "tracelogger": "$TL"}
EOF
    echo "  saved $RAW/$id.kev ($(stat -c %s "$RAW/$id.kev") bytes)"
}

if [[ " ${SCENARIOS[*]} " == *" hogs "* || " ${SCENARIOS[*]} " == *" p10 "* ]]; then
    [ -f build/qnx/hog ] || scripts/build.sh hog
    scp -q "${SCP_OPTS[@]}" build/qnx/hog "$TARGET:/tmp/hog"
fi
if [[ " ${SCENARIOS[*]} " == *" p10 "* ]]; then
    load_qnx_env
    echo "build armgate-p10 (trace only, D-57)"
    qcc -Vgcc_ntox86_64 -std=c11 -Wall -Wextra -Werror -O2 -iquote src/common -DARMGATE_TICK_PRIO=10 \
        src/armgate/*.c src/common/*.c -lm -o build/qnx/armgate-p10
    scp -q "${SCP_OPTS[@]}" build/qnx/armgate-p10 "$TARGET:/tmp/armgate-p10"
fi

for sc in "${SCENARIOS[@]}"; do
    for n in $(seq 1 "$RUNS"); do
        echo "== $sc run $n of $RUNS ($SECS s)"
        resume || true
        sleep 1
        case "$sc" in
            idle)
                vm "on -p 63 $TL >/dev/null 2>&1"
                record idle "$n" 70 "none" ;;
            hogs)
                hogs_and_trace
                record hogs "$n" 70 "two at priority 62" ;;
            aikill)
                vm "on -p 63 sh -c '$TL >/dev/null 2>&1 & sleep $((SECS / 2)); slay -f aiproxy; wait'"
                record aikill "$n" 70 "aiproxy killed at $((SECS / 2)) s"
                vm "cd $REMOTE && on -d -u 2003:2003 -p 10 ./aiproxy >/tmp/aiproxy.log 2>&1 </dev/null"
                sleep 2 ;;
            p10)
                vm "slay -f armgate >/dev/null 2>&1; $(gone armgate); cd /tmp && on -d ./armgate-p10 >/tmp/armgate-p10.log 2>&1 </dev/null"
                sleep 2
                resume || true
                sleep 1
                hogs_and_trace
                record p10 "$n" 10 "two at priority 62"
                restart_gate ;;
        esac
    done
done

resume || true
echo "parse"
"$PY" tools/trace_parse.py
