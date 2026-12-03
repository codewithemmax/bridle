/* tick.c: the 10 ms control loop at SCHED_FIFO 70. Moves the setpoint toward
 * the accepted target, exchanges it with the motor, keeps timing stats and
 * holds the arm on three overruns in a row (R-DL-01). */
#define _QNX_SOURCE
#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <string.h>
#include <sys/neutrino.h>
#include <sys/siginfo.h>
#include <time.h>

#include "armgate.h"
#include "rules.h"

#define TICK_PULSE_CODE (_PULSE_CODE_MINAVAIL + 1)

static uint64_t now_ns(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
        return 0;
    }
    return (uint64_t)ts.tv_sec * 1000000000u + (uint64_t)ts.tv_nsec;
}

/* Next setpoint: linear over the move time, each joint capped at the speed
 * limit for the time since the last tick. Caller holds the lock. */
static void step_motion(armgate_t *g, uint64_t now_ms, float dt_s)
{
    if (g->move_ms == 0u) {
        return;
    }
    float s = (float)(now_ms - g->move_start_ms) / (float)g->move_ms;
    if (s > 1.0f) {
        s = 1.0f;
    }
    float max_step = LIM_VEL_MAX_DPS * dt_s;
    int arrived = 1;
    for (int k = 0; k < LIM_NJOINTS; k++) {
        float want = g->start[k] + (g->target[k] - g->start[k]) * s;
        float d = want - g->st.j[k];
        if (d > max_step) {
            d = max_step;
        } else if (d < -max_step) {
            d = -max_step;
        }
        g->st.j[k] += d;
        if (fabsf(g->target[k] - g->st.j[k]) > LIM_EPS_DEG) {
            arrived = 0;
        }
    }
    g->frac = s;
    if (arrived) {
        for (int k = 0; k < LIM_NJOINTS; k++) {
            g->st.j[k] = g->target[k];
        }
        g->move_ms = 0;
        g->frac = 1.0f;
    }
}

void armgate_fault(armgate_t *g, const char *why)
{
    g->st.mode = MODE_FAULT;
    for (int k = 0; k < LIM_NJOINTS; k++) {
        g->start[k] = g->st.j[k];
        g->target[k] = g->st.j[k];
    }
    g->move_ms = 0;
    g->frac = 1.0f;
    (void)snprintf(g->last, sizeof(g->last), "FAULT:%s:0", why);
}

/* Enter HOLD for a tick-side rule and stop where the arm is (D-25). */
void armgate_hold(armgate_t *g, const char *rule)
{
    /* FAULT is latched (D-30): a later hold (say a late tick right after a monitor brake)
     * must not replace the fault's reason in last=. The arm is already stopped. */
    if (g->st.mode == MODE_FAULT) {
        return;
    }
    if (g->st.mode == MODE_ARMED) {
        g->st.mode = MODE_HOLD;
    }
    for (int k = 0; k < LIM_NJOINTS; k++) {
        g->start[k] = g->st.j[k];
        g->target[k] = g->st.j[k];
    }
    g->move_ms = 0;
    g->frac = 1.0f;
    (void)snprintf(g->last, sizeof(g->last), "HOLD:%s:0", rule);
}

/* One tick of work. release_ns is when this tick was due. */
static void tick_once(armgate_t *g, uint64_t release_ns, uint64_t start_ns, float dt_s)
{
    if (pthread_mutex_lock(&g->lock) != 0) {
        return;
    }
    uint64_t now_ms = start_ns / 1000000u;
    g->tick++;
    uint32_t tick = g->tick;
    armgate_trace_tick_start(tick);
    step_motion(g, now_ms, dt_s);
    armgate_tick_checks(g, now_ms);
    g->st.grip = g->grip_target;

    /* In FAULT the gate stops sending setpoints, so the motor brakes (D-30). */
    if (g->st.mode != MODE_FAULT) {
        float pos[LIM_NJOINTS];
        float grip = 0.0f;
        uint32_t flags = 0;
        motor_reply_t rep;
        if (motor_exchange(tick, g->st.j, g->st.grip, &rep, pos, &grip, &flags) != 0) {
            armgate_fault(g, "motor-lost");
        } else if ((flags & MOTOR_FLAG_MON) != 0u) {
            armgate_fault(g, R_MON_01);       /* the independent monitor braked (S2, OQ-5) */
        } else if ((flags & MOTOR_FLAG_BRAKE) != 0u) {
            armgate_fault(g, "motor-brake");
        } else {
            for (int k = 0; k < LIM_NJOINTS; k++) {
                g->st.j[k] = pos[k];
            }
            g->st.grip = grip;
            armgate_hazards(g, &rep, now_ms);
        }
    }

    /* Timing: lateness of the start, and the deadline 2 ms after release. */
    uint32_t late_us = (uint32_t)((start_ns - release_ns) / 1000u);
    g->jit_us = late_us;
    if (late_us > g->jmax_us) {
        g->jmax_us = late_us;
    }
    /* A tick so late that the motor has already braked holds at once (D-38). */
    if (late_us > MOTOR_BRAKE_MS * 1000u) {
        g->miss++;
        armgate_hold(g, R_DL_01);
    }
    uint64_t end_ns = now_ns();
    if (end_ns - release_ns > (uint64_t)ARMGATE_DEADLINE_US * 1000u) {
        g->miss++;
        g->overrun_run++;
        if (g->overrun_run >= ARMGATE_DL_RUN) {
            armgate_hold(g, R_DL_01);
        }
    } else {
        g->overrun_run = 0;
    }
    (void)pthread_mutex_unlock(&g->lock);
    armgate_trace_tick_end(tick, (uint32_t)((now_ns() - start_ns) / 1000u));
    if (tick % 3u == 0u) {
        armgate_state_ready(); /* about 33 Hz to /dev/arm/state readers (C1) */
    }
}

static void *tick_main(void *arg)
{
    armgate_t *g = arg;
    int chid = ChannelCreate(_NTO_CHF_PRIVATE);
    if (chid == -1) {
        fprintf(stderr, "armgate: tick ChannelCreate: %s\n", strerror(errno));
        return NULL;
    }
    int coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
    if (coid == -1) {
        fprintf(stderr, "armgate: tick ConnectAttach: %s\n", strerror(errno));
        return NULL;
    }
    struct sigevent ev;
    SIGEV_PULSE_INIT(&ev, coid, ARMGATE_TICK_PRIO, TICK_PULSE_CODE, 0);
    timer_t timer;
    if (timer_create(CLOCK_MONOTONIC, &ev, &timer) != 0) {
        fprintf(stderr, "armgate: timer_create: %s\n", strerror(errno));
        return NULL;
    }
    struct itimerspec its = {
        .it_value = {0, ARMGATE_TICK_US * 1000},
        .it_interval = {0, ARMGATE_TICK_US * 1000},
    };
    if (timer_settime(timer, 0, &its, NULL) != 0) {
        fprintf(stderr, "armgate: timer_settime: %s\n", strerror(errno));
        return NULL;
    }

    /* A tick is due one period after the previous one started. Measuring each
     * tick against the last (not a fixed grid) keeps a small rate difference
     * between the timer and CLOCK_MONOTONIC, as seen under QEMU, from piling up
     * into false lateness; real lateness still shows (D-38). */
    const uint64_t period = (uint64_t)ARMGATE_TICK_US * 1000u;
    uint64_t prev_start = 0;
    for (;;) {
        struct _pulse pulse;
        if (MsgReceivePulse(chid, &pulse, sizeof(pulse), NULL) == -1) {
            fprintf(stderr, "armgate: MsgReceivePulse: %s\n", strerror(errno));
            continue;
        }
        if (pulse.code != TICK_PULSE_CODE) {
            continue;
        }
        uint64_t start = now_ns();
        if (prev_start == 0u) {
            prev_start = start - period;
        }
        uint64_t release = prev_start + period;
        if (release > start) {
            release = start; /* early pulse: no lateness */
        }
        float dt_s = (float)(start - prev_start) / 1e9f;
        prev_start = start;
        tick_once(g, release, start, dt_s);
    }
    return NULL;
}

int armgate_tick_start(armgate_t *g)
{
    pthread_attr_t attr;
    struct sched_param sp;
    pthread_t tid;
    int rc = pthread_attr_init(&attr);
    if (rc == 0) {
        rc = pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
    }
    if (rc == 0) {
        rc = pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
    }
    if (rc == 0) {
        memset(&sp, 0, sizeof(sp));
        sp.sched_priority = ARMGATE_TICK_PRIO;
        rc = pthread_attr_setschedparam(&attr, &sp);
    }
    if (rc == 0) {
        rc = pthread_create(&tid, &attr, tick_main, g);
    }
    if (rc != 0) {
        fprintf(stderr, "armgate: tick thread at FIFO %d: %s\n", ARMGATE_TICK_PRIO, strerror(rc));
        return -1;
    }
    (void)pthread_setname_np(tid, "tick");
    return 0;
}
