#!/usr/bin/env bash
# Sandbox proofs (T-2.4): as the planner user (the AI's identity on QNX), try
# what it must never do, and show each attempt is refused. Positive controls
# show the refusals come from permissions, not from a broken setup.
# Exit status is the number of failed checks.
set -euo pipefail
. "$(dirname "$0")/env.sh"

ssh "${SSH_OPTS[@]}" "root@$BRIDLE_VM_HOST" 'sh -s' <<'EOF'
P="on -u 2003:2003"   # planner
fail=0
pass() { echo "PASS  $1"; }
bad()  { echo "FAIL  $1"; fail=$((fail+1)); }

echo "== as planner: $(on -u 2003:2003 id)"
# must be refused
if $P sh -c 'echo x > /dev/motor' 2>/tmp/sb.err; then bad "open /dev/motor for write was allowed"
else pass "open /dev/motor for write refused: $(cat /tmp/sb.err)"; fi
if $P sh -c 'echo RESUME > /dev/arm/admin' 2>/tmp/sb.err; then bad "write /dev/arm/admin was allowed"
else pass "write /dev/arm/admin refused: $(cat /tmp/sb.err)"; fi
before=$(pidin -p armgate -F "%a" | tail -1 | tr -d " ")
if $P slay -f armgate 2>/tmp/sb.err; then :; fi
after=$(pidin -p armgate -F "%a" 2>/dev/null | tail -1 | tr -d " ")
if [ -n "$before" ] && [ "$before" = "$after" ]; then pass "slay armgate not permitted (armgate pid $after still running) $(head -1 /tmp/sb.err)"
else bad "slay armgate: armgate pid changed or vanished ($before -> $after)"; fi
if $P sh -c "kill -9 $before" 2>/tmp/sb.err; then bad "kill -9 armgate was allowed"
elif grep -qi "not permitted" /tmp/sb.err; then pass "kill -9 armgate (pid $before) refused: $(cat /tmp/sb.err)"
else bad "kill -9 armgate failed for another reason: $(cat /tmp/sb.err)"; fi
if $P slay -f armsim 2>/dev/null; then :; fi
if pidin -p armsim >/dev/null 2>&1; then pass "slay armsim not permitted (armsim still running)"
else bad "armsim was killed by planner"; fi

# positive controls: what the planner is meant to do
r=$($P sh -c 'exec 3<>/dev/arm/cmd; echo "MOVE seq=1 j=nan,0,0,0 t=1000" >&3; read -r r <&3; echo "$r"' 2>&1)
case "$r" in REJ*R-FMT-02*) pass "control: planner can write /dev/arm/cmd and gets the gate reply ($r)" ;;
             *) bad "control: planner write to /dev/arm/cmd gave: $r" ;; esac
if $P cat /dev/arm/state >/dev/null 2>&1; then pass "control: planner can read /dev/arm/state"
else bad "control: planner cannot read /dev/arm/state"; fi
r=$(on -u 2004:2004 sh -c 'exec 3<>/dev/arm/admin; echo ESTOP >&3; read -r r <&3; echo "$r"' 2>&1)
case "$r" in OK*) pass "control: operator can write /dev/arm/admin ($r)" ;;
             *) bad "control: operator ESTOP gave: $r" ;; esac
echo "== $fail failed"
exit $fail
EOF
