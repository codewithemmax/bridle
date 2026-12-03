/* motor.c: the simulated motor. An ideal servo that follows the gate's
 * setpoints, brakes when they stop for 30 ms, and only releases the brake on a
 * setpoint equal to where it is holding (D-29). */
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

#include "armsim.h"

#define CHECK_PULSE_CODE (_PULSE_CODE_MINAVAIL + 1)

uint64_t armsim_now_ns(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
        return 0;
    }
    return (uint64_t)ts.tv_sec * 1000000000u + (uint64_t)ts.tv_nsec;
}

void armsim_init(armsim_t *m)
{
    static const float rest[LIM_NJOINTS] = ARMSIM_REST_J;
    memset(m, 0, sizeof(*m));
    (void)pthread_mutex_init(&m->lock, NULL);
    for (int k = 0; k < LIM_NJOINTS; k++) {
        m->pos[k] = rest[k];
    }
    m->braked = 1; /* braked until the gate sends a matching setpoint */
    armsim_sensors_init(m);
}

static void fill_reply(const armsim_t *m, motor_reply_t *rep)
{
    memset(rep, 0, sizeof(*rep));
    for (int k = 0; k < LIM_NJOINTS; k++) {
        rep->pos[k] = m->pos[k];
    }
    rep->grip = m->grip;
    rep->flags = (m->braked ? MOTOR_FLAG_BRAKE : 0u) | (m->mon ? MOTOR_FLAG_MON : 0u);
    rep->temp_c = m->temp_c;
    rep->temp_seq = m->temp_seq;
    rep->dist_cm = m->dist_cm;
    rep->dist_seq = m->dist_seq;
}

static int matches_held(const armsim_t *m, const motor_setpoint_t *sp)
{
    for (int k = 0; k < LIM_NJOINTS; k++) {
        if (!isfinite(sp->sp[k]) || fabsf(sp->sp[k] - m->pos[k]) > MOTOR_SP_EPS_DEG) {
            return 0;
        }
    }
    return 1;
}

/* For the S2 measurement only: when did the motor first go past a joint limit? armsim does
 * not act on it; braking is armwatch's job, and the gate's before that. */
static void note_past_limit(armsim_t *m)
{
    static const float lo[LIM_NJOINTS] = {LIM_J0_MIN, LIM_J1_MIN, LIM_J2_MIN, LIM_J3_MIN};
    static const float hi[LIM_NJOINTS] = {LIM_J0_MAX, LIM_J1_MAX, LIM_J2_MAX, LIM_J3_MAX};
    if (m->past_ns != 0u) {
        return;
    }
    for (int k = 0; k < LIM_NJOINTS; k++) {
        if (m->pos[k] < lo[k] || m->pos[k] > hi[k]) {
            m->past_ns = armsim_now_ns();
            m->past_joint = k;
            return;
        }
    }
}

void armsim_monitor_brake(armsim_t *m, const char *reason, int joint)
{
    if (pthread_mutex_lock(&m->lock) != 0) {
        return;
    }
    uint64_t now = armsim_now_ns();
    int first = !m->mon;
    if (first) {
        m->braked = 1;
        m->mon = 1;
        m->n_brake++;
    }
    double after_ms = (m->past_ns != 0u && now >= m->past_ns) ? (double)(now - m->past_ns) / 1e6 : -1.0;
    int past_joint = m->past_joint;
    float pos[LIM_NJOINTS];
    for (int k = 0; k < LIM_NJOINTS; k++) {
        pos[k] = m->pos[k];
    }
    (void)pthread_mutex_unlock(&m->lock);
    if (!first) {
        return;
    }
    if (after_ms >= 0.0) {
        printf("armsim: BRAKE by monitor %s joint=%d at %.1f,%.1f,%.1f,%.1f, %.1f ms after joint %d first passed its limit\n",
               reason, joint, (double)pos[0], (double)pos[1], (double)pos[2], (double)pos[3], after_ms, past_joint);
    } else {
        printf("armsim: BRAKE by monitor %s joint=%d at %.1f,%.1f,%.1f,%.1f\n", reason, joint,
               (double)pos[0], (double)pos[1], (double)pos[2], (double)pos[3]);
    }
    (void)fflush(stdout);
}

void armsim_exchange(armsim_t *m, const motor_setpoint_t *sp, motor_reply_t *rep)
{
    if (pthread_mutex_lock(&m->lock) != 0) {
        memset(rep, 0, sizeof(*rep));
        rep->flags = MOTOR_FLAG_BRAKE;
        return;
    }
    m->last_sp_ns = armsim_now_ns();
    m->tick = sp->tick;
    m->n_sp++;
    if (m->braked && matches_held(m, sp)) {
        m->braked = 0;
        m->mon = 0;
        m->past_ns = 0;
        printf("armsim: brake released by a setpoint at the held position (tick %u)\n",
               sp->tick);
        (void)fflush(stdout);
    }
    if (!m->braked) {
        int finite = 1;
        for (int k = 0; k < LIM_NJOINTS; k++) {
            finite = finite && isfinite(sp->sp[k]);
        }
        if (finite && isfinite(sp->grip)) {
            for (int k = 0; k < LIM_NJOINTS; k++) {
                m->pos[k] = sp->sp[k];
            }
            m->grip = sp->grip;
            note_past_limit(m);
        }
    }
    armsim_sensors_update(m);
    fill_reply(m, rep);
    (void)pthread_mutex_unlock(&m->lock);
}

void armsim_query(armsim_t *m, motor_reply_t *rep)
{
    if (pthread_mutex_lock(&m->lock) != 0) {
        memset(rep, 0, sizeof(*rep));
        rep->flags = MOTOR_FLAG_BRAKE;
        return;
    }
    fill_reply(m, rep);
    (void)pthread_mutex_unlock(&m->lock);
}

void armsim_check(armsim_t *m)
{
    if (pthread_mutex_lock(&m->lock) != 0) {
        return;
    }
    /* Read the clock under the lock: read before it, a setpoint landing in between made
     * now - last negative, which wrapped to a huge age and braked for no reason. */
    uint64_t now_ns = armsim_now_ns();
    if (!m->braked && m->last_sp_ns != 0u && now_ns > m->last_sp_ns &&
        now_ns - m->last_sp_ns > (uint64_t)MOTOR_BRAKE_MS * 1000000u) {
        m->braked = 1;
        m->n_brake++;
        printf("armsim: BRAKE no setpoint for %.1f ms (last gate tick %u) at %.1f,%.1f,%.1f,%.1f\n",
               (double)(now_ns - m->last_sp_ns) / 1e6, m->tick, (double)m->pos[0],
               (double)m->pos[1], (double)m->pos[2], (double)m->pos[3]);
        (void)fflush(stdout);
    }
    (void)pthread_mutex_unlock(&m->lock);
}

size_t armsim_snapshot(armsim_t *m, char *buf, size_t size)
{
    int n;
    if (pthread_mutex_lock(&m->lock) != 0) {
        n = snprintf(buf, size, "MS brake=1\n");
    } else {
        n = snprintf(buf, size, "MS tick=%u pos=%.1f,%.1f,%.1f,%.1f g=%.1f brake=%d sp=%u brakes=%u mon=%d\n",
                     m->tick, (double)m->pos[0], (double)m->pos[1], (double)m->pos[2],
                     (double)m->pos[3], (double)m->grip, m->braked, m->n_sp, m->n_brake, m->mon);
        (void)pthread_mutex_unlock(&m->lock);
    }
    if (n < 0) {
        return 0;
    }
    return ((size_t)n < size) ? (size_t)n : size - 1;
}

static void *brake_main(void *arg)
{
    armsim_t *m = arg;
    int chid = ChannelCreate(_NTO_CHF_PRIVATE);
    int coid = (chid == -1) ? -1 : ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
    if (coid == -1) {
        fprintf(stderr, "armsim: brake channel: %s\n", strerror(errno));
        return NULL;
    }
    struct sigevent ev;
    SIGEV_PULSE_INIT(&ev, coid, ARMSIM_BRAKE_PRIO, CHECK_PULSE_CODE, 0);
    timer_t timer;
    struct itimerspec its = {
        .it_value = {0, ARMSIM_CHECK_US * 1000},
        .it_interval = {0, ARMSIM_CHECK_US * 1000},
    };
    if (timer_create(CLOCK_MONOTONIC, &ev, &timer) != 0 ||
        timer_settime(timer, 0, &its, NULL) != 0) {
        fprintf(stderr, "armsim: brake timer: %s\n", strerror(errno));
        return NULL;
    }
    for (;;) {
        struct _pulse pulse;
        if (MsgReceivePulse(chid, &pulse, sizeof(pulse), NULL) == -1) {
            fprintf(stderr, "armsim: MsgReceivePulse: %s\n", strerror(errno));
            continue;
        }
        if (pulse.code == CHECK_PULSE_CODE) {
            armsim_check(m);
        }
    }
    return NULL;
}

int armsim_brake_start(armsim_t *m)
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
        sp.sched_priority = ARMSIM_BRAKE_PRIO;
        rc = pthread_attr_setschedparam(&attr, &sp);
    }
    if (rc == 0) {
        rc = pthread_create(&tid, &attr, brake_main, m);
    }
    if (rc != 0) {
        fprintf(stderr, "armsim: brake thread at FIFO %d: %s\n", ARMSIM_BRAKE_PRIO, strerror(rc));
        return -1;
    }
    (void)pthread_setname_np(tid, "brake");
    return 0;
}
