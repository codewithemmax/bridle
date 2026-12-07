/* armwatch: the independent safety monitor (S2, T-6.2, context/2 sections 2 and 7).
 *
 * Every 10 ms at SCHED_FIFO 71 it reads /dev/motor/state and checks what the motor is
 * actually doing with its own short code (context/4 C rule 11: no validate.c, no fk.c):
 * joint limits, joint speed and the table plane. On a breach it writes
 * "BRAKE reason=R-MON-01 joint=<n>" to /dev/motor/brake; armsim brakes at once and flags
 * it, and armgate latches FAULT R-MON-01. It never commands motion and never releases a
 * brake. Margins keep it from tripping on normal motion: it is there for a gate bug.
 *
 * Starts as root, raises its own priority, drops to the monitor user (2005), then opens
 * /dev/motor/brake, which is 0600 and owned by that user. */
#define _QNX_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "check.h"
#include "limits.h"
#include "privdrop.h"
#include "users.h"

#define WATCH_PRIO 71         /* between the gate tick (70) and the motor brake check (72) */
#define PERIOD_NS 10000000L   /* 10 ms */
#define OFFSET_NS 5000000L    /* first sample 5 ms after start, off the gate's phase */

static double now_s(void)
{
    struct timespec ts;
    (void)clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

/* One MS line per open of /dev/motor/state. 0 on success. */
static int read_motor(sample_t *s)
{
    char buf[200];
    int fd = open("/dev/motor/state", O_RDONLY);
    if (fd == -1) {
        return -1;
    }
    ssize_t n = read(fd, buf, sizeof(buf) - 1u);
    (void)close(fd);
    if (n <= 0) {
        return -1;
    }
    buf[n] = '\0';
    memset(s, 0, sizeof(*s));
    const char *p = strstr(buf, "pos=");
    const char *b = strstr(buf, "brake=");
    const char *m = strstr(buf, "mon=");
    const char *t = strstr(buf, "tick=");
    if (p == NULL || b == NULL ||
        sscanf(p, "pos=%f,%f,%f,%f", &s->pos[0], &s->pos[1], &s->pos[2], &s->pos[3]) != 4 ||
        sscanf(b, "brake=%d", &s->brake) != 1) {
        return -1; /* "MS brake=1" alone: braked, nothing to check */
    }
    if (m != NULL) {
        (void)sscanf(m, "mon=%d", &s->mon);
    }
    if (t != NULL) {
        (void)sscanf(t, "tick=%u", &s->tick);
    }
    return 0;
}

int main(void)
{
    struct sched_param sp;
    memset(&sp, 0, sizeof(sp));
    sp.sched_priority = WATCH_PRIO;
    int rc = pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);
    if (rc != EOK) {
        fprintf(stderr, "armwatch: FIFO %d: %s\n", WATCH_PRIO, strerror(rc));
        return 1;
    }
    if (bridle_drop_to("armwatch", BRIDLE_UID_MONITOR) != 0) {
        return 1;
    }
    int brake_fd = open("/dev/motor/brake", O_WRONLY);
    if (brake_fd == -1) {
        fprintf(stderr, "armwatch: open /dev/motor/brake: %s\n", strerror(errno));
        return 1;
    }
    printf("armwatch: watching /dev/motor/state every 10 ms at FIFO %d\n", WATCH_PRIO);
    (void)fflush(stdout);

    struct timespec next;
    (void)clock_gettime(CLOCK_MONOTONIC, &next);
    next.tv_nsec += OFFSET_NS;
    sample_t old;
    double old_t = 0.0;
    int have_old = 0;
    int read_fail_logged = 0;
    for (;;) {
        if (next.tv_nsec >= 1000000000L) {
            next.tv_sec++;
            next.tv_nsec -= 1000000000L;
        }
        (void)clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &next, NULL);
        next.tv_nsec += PERIOD_NS;

        sample_t s;
        double t = now_s();
        if (read_motor(&s) != 0) {
            if (!read_fail_logged) {
                printf("armwatch: cannot read /dev/motor/state; nothing to check until it answers\n");
                (void)fflush(stdout);
                read_fail_logged = 1;
            }
            have_old = 0;
            continue;
        }
        read_fail_logged = 0;
        if (s.brake) {
            have_old = 0; /* braked: nothing moves, and the next release may jump */
            continue;
        }
        char what[96];
        int k = breach(&s, have_old ? &old : NULL, t - old_t, what, sizeof(what));
        if (k >= 0) {
            char line[48];
            int n = snprintf(line, sizeof(line), "BRAKE reason=R-MON-01 joint=%d\n", k);
            ssize_t w = (n > 0) ? write(brake_fd, line, (size_t)n) : -1;
            if (w != n) {
                /* armsim restarted since we opened it: the old fd is gone, so open again */
                (void)close(brake_fd);
                brake_fd = open("/dev/motor/brake", O_WRONLY);
                w = (brake_fd != -1 && n > 0) ? write(brake_fd, line, (size_t)n) : -1;
            }
            printf("armwatch: BRAKE R-MON-01: %s (motor tick %u)%s\n", what, s.tick,
                   w == n ? "" : ", but the brake write failed");
            (void)fflush(stdout);
            have_old = 0;
            continue;
        }
        if (!have_old || t - old_t >= SPEED_MIN_DT_S) {
            old = s;
            old_t = t;
            have_old = 1;
        }
    }
}
