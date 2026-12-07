#!/usr/bin/env bash
# T-6.3a proof, no VM needed: a stub `ssh` runs the command locally against a stub `pidin`
# that, like the real one, exits 0 whether or not anything matches.
# s2-demo.sh must FAIL when armwatch is not running and get past the check when it is.
set -uo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
cat > "$d/ssh" <<'S'
#!/bin/sh
for last; do :; done
exec sh -c "$last"
S
cat > "$d/pidin" <<'S'
#!/bin/sh
# prints a header always; a process line for each name in $STUB_RUNNING that matches -p
echo "                  name"
for n in $STUB_RUNNING; do case "$n" in *"$2"*) echo "data/bridle/$n";; esac; done
exit 0
S
chmod +x "$d/ssh" "$d/pidin"
fail=0
echo "1. the check itself"
cmd=$(pidin_has armwatch)
STUB_RUNNING="armgate" PATH="$d:$PATH" sh -c "$cmd" && { echo "  FAIL: said armwatch runs when it does not"; fail=1; } || echo "  ok: not running -> non-zero"
STUB_RUNNING="armgate armwatch" PATH="$d:$PATH" sh -c "$cmd" && echo "  ok: running -> zero" || { echo "  FAIL: missed a running armwatch"; fail=1; }
STUB_RUNNING="armgate-p10" PATH="$d:$PATH" sh -c "$(pidin_has armgate)" && { echo "  FAIL: armgate-p10 counted as armgate"; fail=1; } || echo "  ok: armgate-p10 is not armgate"
echo "2. s2-demo.sh without armwatch must fail at the check"
out=$(STUB_RUNNING="armgate armsim" PATH="$d:$PATH" bash scripts/s2-demo.sh 2>&1); rc=$?
if [ $rc -ne 0 ] && echo "$out" | grep -q "armwatch is not running"; then echo "  ok: exit $rc, 'armwatch is not running'"; else echo "  FAIL: rc=$rc"; echo "$out" | tail -3; fail=1; fi
echo "3. with armwatch running it gets past the check"
out=$(STUB_RUNNING="armgate armsim armwatch" PATH="$d:$PATH" timeout 20 bash scripts/s2-demo.sh 2>&1)
echo "$out" | grep -q "armwatch is not running" && { echo "  FAIL: stopped at the check"; fail=1; } || echo "  ok: not stopped at the check"
exit $fail
