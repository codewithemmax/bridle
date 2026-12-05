/* control.c: armgate's command path. Runs validate.c on each line under the
 * lock, applies the verdict to the motion state and formats the state line. */
#define _QNX_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "armgate.h"
#include "rules.h"

uint64_t armgate_now_ms(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
        return 0;
    }
    return (uint64_t)ts.tv_sec * 1000u + (uint64_t)ts.tv_nsec / 1000000u;
}

void armgate_init(armgate_t *g, uint64_t now_ms)
{
    static const float rest[LIM_NJOINTS] = ARMGATE_REST_J;
    memset(g, 0, sizeof(*g));
    (void)pthread_mutex_init(&g->lock, NULL);
    gate_init(&g->st, rest, now_ms); /* starts in HOLD (D-24) */
    for (int k = 0; k < LIM_NJOINTS; k++) {
        g->start[k] = rest[k];
        g->target[k] = rest[k];
    }
    g->frac = 1.0f;
    (void)snprintf(g->last, sizeof(g->last), "-");
}

/* Stop where the arm is now (D-25). Caller holds the lock. */
static void stop_here(armgate_t *g)
{
    for (int k = 0; k < LIM_NJOINTS; k++) {
        g->start[k] = g->st.j[k];
        g->target[k] = g->st.j[k];
    }
    g->move_ms = 0;
    g->frac = 1.0f;
}

static void apply_verdict(armgate_t *g, const verdict_t *v, uint64_t now_ms)
{
    switch (v->action) {
    case ACT_MOVE:
        for (int k = 0; k < LIM_NJOINTS; k++) {
            g->start[k] = g->st.j[k];
            g->target[k] = v->target[k];
        }
        g->move_start_ms = now_ms;
        g->move_ms = v->duration_ms;
        g->frac = 0.0f;
        break;
    case ACT_GRIP:
        g->grip_target = v->grip;
        break;
    case ACT_STOP:
    case ACT_ESTOP:
        stop_here(g);
        break;
    default:
        break;
    }
}

/* Pull "seq=N" out of a reply for the last= field. */
static unsigned long reply_seq(const char *reply)
{
    const char *p = strstr(reply, "seq=");
    return (p != NULL) ? strtoul(p + 4, NULL, 10) : 0ul;
}

void armgate_command(armgate_t *g, gate_path_t path, const char *line, char *reply,
                     size_t reply_size)
{
    verdict_t v;
    gate_state_t next;
    uint64_t now = armgate_now_ms();

    if (pthread_mutex_lock(&g->lock) != 0) {
        (void)snprintf(reply, reply_size, "REJ seq=0 rule=R-FMT-01 msg=\"gate busy\"");
        return;
    }
    const gate_state_t in = g->st;   /* the inputs, for the decision log (D-60) */
    gate_check(&in, path, line, now, &v, &next);
    g->st = next;
    if (v.ok) {
        apply_verdict(g, &v, now);
        /* Heartbeats are keep-alives, not decisions: they must not hide the reason for
         * the last hold or refusal in last=, nor inflate ok= (10 per second). */
        if (v.action != ACT_HB) {
            g->n_ok++;
            (void)snprintf(g->last, sizeof(g->last), "OK:-:%lu", reply_seq(v.reply));
        }
    } else {
        g->n_rej++;
        (void)snprintf(g->last, sizeof(g->last), "REJ:%s:%lu", v.rule, reply_seq(v.reply));
    }
    (void)pthread_mutex_unlock(&g->lock);
    (void)snprintf(reply, reply_size, "%s", v.reply);
    /* File I/O after the lock is released, so the tick never waits on it. */
    armgate_log_decision(now, path, &in, v.ok, v.rule, line, v.reply);
    armgate_trace_decision((uint32_t)reply_seq(v.reply), v.ok);
}

/* Plan dry-run rate cap: resource manager thread only, so no lock (D-72). */
static double s_plan_tokens = ARMGATE_PLAN_RATE_CAP;
static uint64_t s_plan_ms;

static int plan_rate_ok(uint64_t now)
{
    if (now > s_plan_ms) {
        s_plan_tokens += (double)(now - s_plan_ms) * ARMGATE_PLAN_RATE_PER_S / 1000.0;
        if (s_plan_tokens > ARMGATE_PLAN_RATE_CAP) {
            s_plan_tokens = ARMGATE_PLAN_RATE_CAP;
        }
        s_plan_ms = now;
    }
    if (s_plan_tokens < 1.0) {
        return 0;
    }
    s_plan_tokens -= 1.0;
    return 1;
}

void armgate_plan(armgate_t *g, gate_path_t path, const char *line, char *reply,
                  size_t reply_size)
{
    uint64_t now = armgate_now_ms();
    if (!plan_rate_ok(now)) {
        (void)snprintf(reply, reply_size, "PLAN rej n=0 step=0 seq=0 rule=%s msg=\"%s\"",
                       R_RATE_01, MSG_RATE_01);
        return;
    }
    gate_state_t start;
    uint64_t start_ms = now;
    if (pthread_mutex_lock(&g->lock) != 0) {
        (void)snprintf(reply, reply_size, "PLAN rej n=0 step=0 seq=0 rule=R-FMT-01 msg=\"gate busy\"");
        return;
    }
    start = g->st; /* a copy: the dry-run never sees the real state again */
    if (g->move_ms > 0u && g->frac < 1.0f) {
        /* A move is still running: assume it arrives, and start the plan from there. */
        for (int k = 0; k < LIM_NJOINTS; k++) {
            start.j[k] = g->target[k];
        }
        uint64_t end = g->move_start_ms + g->move_ms;
        start_ms = (end > now) ? end : now;
    }
    (void)pthread_mutex_unlock(&g->lock);

    plan_verdict_t pv;
    gate_plan(&start, path, line, start_ms, &pv); /* outside the lock: the tick never waits */
    (void)snprintf(reply, reply_size, "%s", pv.reply);
    armgate_log_plan(start_ms, &start, pv.ok, pv.rule, line, pv.reply);
}

/* R-WDG-01: an armed arm with no heartbeat for 300 ms holds and stops. */
void armgate_tick_checks(armgate_t *g, uint64_t now_ms)
{
    if (g->st.mode != MODE_ARMED) {
        return;
    }
    uint64_t age = (now_ms > g->st.last_hb_ms) ? now_ms - g->st.last_hb_ms : 0u;
    if (!g->st.hb_seen || age > LIM_HB_TIMEOUT_MS) {
        armgate_hold(g, R_WDG_01);
    }
}

static const char *mode_name(gate_mode_t m)
{
    switch (m) {
    case MODE_ARMED: return "ARMED";
    case MODE_HOLD: return "HOLD";
    default: return "FAULT";
    }
}

/* Heartbeat age in ms, or -1 before the first one. Caller holds the lock. */
static long long hb_age(const armgate_t *g)
{
    if (!g->st.hb_seen) {
        return -1;
    }
    uint64_t now = armgate_now_ms();
    return (now > g->st.last_hb_ms) ? (long long)(now - g->st.last_hb_ms) : 0;
}

static const char *zone_text(const armgate_t *g, char *z, size_t size)
{
    if (!g->st.zone_on) {
        return "none";
    }
    (void)snprintf(z, size, "%.2f,%.2f,%.2f,%.2f", (double)g->st.zone[0], (double)g->st.zone[1],
                   (double)g->st.zone[2], (double)g->st.zone[3]);
    return z;
}

size_t armgate_snapshot(armgate_t *g, char *buf, size_t size)
{
    char zbuf[48];
    int n;
    if (pthread_mutex_lock(&g->lock) != 0) {
        n = snprintf(buf, size, "ST mode=FAULT\n");
    } else {
        n = snprintf(buf, size,
                     "ST tick=%u mode=%s j=%.1f,%.1f,%.1f,%.1f g=%.1f hb=%lld jit=%u jmax=%u "
                     "miss=%u ok=%u rej=%u last=%s frac=%.2f temp=%.1f dist=%.1f zone=%s sok=%d,%d\n",
                     g->tick, mode_name(g->st.mode), (double)g->st.j[0], (double)g->st.j[1],
                     (double)g->st.j[2], (double)g->st.j[3], (double)g->st.grip, hb_age(g), g->jit_us,
                     g->jmax_us, g->miss, g->n_ok, g->n_rej, g->last, (double)g->frac,
                     (double)g->temp.val, (double)g->dist.val, zone_text(g, zbuf, sizeof(zbuf)),
                     !g->temp.bad, !g->dist.bad);
        (void)pthread_mutex_unlock(&g->lock);
    }
    if (n < 0) {
        return 0;
    }
    return ((size_t)n < size) ? (size_t)n : size - 1;
}
