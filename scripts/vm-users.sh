#!/usr/bin/env bash
# Add Bridle's service users to the VM (D-34). Safe to run again: only missing
# lines are added. No password, no login shell. The VM image is not rebuilt;
# /etc lives on /data and survives reboots. Undo by deleting the five lines.
set -euo pipefail
. "$(dirname "$0")/env.sh"

# name uid (gid = uid) - keep in step with src/common/users.h
USERS="gate:2001 motor:2002 planner:2003 operator:2004 monitor:2005"

ssh -n "${SSH_OPTS[@]}" "root@$BRIDLE_VM_HOST" "
for e in $USERS; do
    name=\${e%%:*}; id=\${e##*:}
    grep -q \"^\$name:\" /etc/group  || echo \"\$name::\$id:\" >> /etc/group
    grep -q \"^\$name:\" /etc/passwd || echo \"\$name:x:\$id:\$id:Bridle \$name:/data/bridle:/bin/false\" >> /etc/passwd
done
grep -E '^(gate|motor|planner|operator|monitor):' /etc/passwd
"
