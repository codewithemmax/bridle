/* privdrop.h: give up root after start-up (context/4 C rule 10). Threads keep
 * the priority they were created with; open fds and attached paths stay. The
 * caller exits if this fails, so a service never runs as root by accident.
 * QNX-only. */
#ifndef BRIDLE_PRIVDROP_H
#define BRIDLE_PRIVDROP_H

#include <errno.h>
#include <grp.h>
#include <sys/procmgr.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static inline int bridle_drop_to(const char *who, uid_t uid)
{
    /* Without the priority ability a non-root process is capped at the
     * unprivileged maximum (63), which would pull the 70 tick and the 72 brake
     * check down. Keep only what context/4 C rule 10 names, deny and lock the
     * rest, then leave root. */
    int rc = procmgr_ability(
        0, PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | PROCMGR_AOP_LOCK | PROCMGR_AID_PRIORITY,
        PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | PROCMGR_AOP_LOCK | PROCMGR_AID_PATHSPACE,
        PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | PROCMGR_AOP_LOCK | PROCMGR_AID_PUBLIC_CHANNEL,
        PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK | PROCMGR_AID_EOL);
    if (rc != EOK) {
        fprintf(stderr, "%s: procmgr_ability: %s\n", who, strerror(rc));
        return -1;
    }
    gid_t gid = (gid_t)uid; /* each service user has its own group (D-34) */
    if (setgroups(1, &gid) != 0 || setgid(gid) != 0 || setuid(uid) != 0) {
        fprintf(stderr, "%s: cannot drop to uid %d: %s\n", who, (int)uid, strerror(errno));
        return -1;
    }
    if (getuid() != uid || geteuid() != uid || setuid(0) == 0) {
        fprintf(stderr, "%s: still privileged after the drop\n", who);
        return -1;
    }
    printf("%s: running as uid %d\n", who, (int)uid);
    (void)fflush(stdout);
    return 0;
}

#endif /* BRIDLE_PRIVDROP_H */
