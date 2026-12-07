/* hazard.c: the gate's use of the two simulated sensors (S4, D-62, context/2 section 6).
 * Every tick, with the lock held, after the motor exchange:
 *   R-SNS-01  a reading whose counter or value has not changed for LIM_SNS_TIMEOUT_MS is
 *             not trusted: HOLD, and RESUME is refused until it is trusted (validate.c)
 *   zone      only a trusted temperature over LIM_TEMP_MAX_C makes the heat-zone box
 *   R-HEAT-01 a move whose remaining path enters the zone stops where the arm is
 *   R-PROX-01 a move that brings the gripper closer than LIM_PROX_MIN_CM, and still closer,
 *             stops where the arm is (moves away are allowed)
 * D-78: the zone and R-PROX-01 decide on the median of the last three readings (median3.c), so
 * one noisy reading cannot flip them; R-SNS-01 still tracks the raw readings. */
#include <stdio.h>

#include "armgate.h"
#include "fk.h"
#include "rules.h"

static void track(armgate_sensor_t *s, float v, uint32_t seq, uint64_t now_ms)
{
    if (!s->seen || (seq != s->seq && v != s->val)) {
        s->changed_ms = now_ms;
    }
    s->seen = 1;
    s->seq = seq;
    s->val = v;
    s->bad = (now_ms - s->changed_ms) > LIM_SNS_TIMEOUT_MS;
    s->filt = median3_push(&s->med, v, seq);
}

/* Stop the current move where the arm is, keep the mode, report the rule in last=. */
static void stop_for(armgate_t *g, const char *rule)
{
    for (int k = 0; k < LIM_NJOINTS; k++) {
        g->start[k] = g->st.j[k];
        g->target[k] = g->st.j[k];
    }
    g->move_ms = 0;
    g->frac = 1.0f;
    (void)snprintf(g->last, sizeof(g->last), "REJ:%s:0", rule);
}

static int path_in_zone(const armgate_t *g)
{
    for (int k = 0; k <= GEO_PATH_SAMPLES; k++) {
        float s = (float)k / (float)GEO_PATH_SAMPLES;
        float j[LIM_NJOINTS];
        for (int i = 0; i < LIM_NJOINTS; i++) {
            j[i] = g->st.j[i] + (g->target[i] - g->st.j[i]) * s;
        }
        vec3_t p = fk_tip(j);
        if (p.x >= g->st.zone[0] && p.x <= g->st.zone[2] && p.z >= g->st.zone[1] && p.z <= g->st.zone[3]) {
            return 1;
        }
    }
    return 0;
}

void armgate_hazards(armgate_t *g, const motor_reply_t *r, uint64_t now_ms)
{
    float prev_dist = g->dist.filt;
    int had_dist = g->dist.seen;
    track(&g->temp, r->temp_c, r->temp_seq, now_ms);
    track(&g->dist, r->dist_cm, r->dist_seq, now_ms);

    g->st.sns_bad = g->temp.bad || g->dist.bad;
    if (g->st.sns_bad && g->st.mode == MODE_ARMED) {
        armgate_hold(g, R_SNS_01);
    }
    g->st.temp_c = g->temp.filt;    /* the value the zone was decided on */
    g->st.zone_on = !g->temp.bad && g->temp.filt > LIM_TEMP_MAX_C;
    g->st.zone[0] = GEO_KETTLE_X0;
    g->st.zone[1] = GEO_KETTLE_Z0;
    g->st.zone[2] = GEO_KETTLE_X1;
    g->st.zone[3] = GEO_KETTLE_Z1;

    if (g->move_ms == 0u || g->st.mode != MODE_ARMED) {
        return;
    }
    if (g->st.zone_on && path_in_zone(g)) {
        stop_for(g, R_HEAT_01);
    } else if (!g->dist.bad && had_dist && g->dist.filt < LIM_PROX_MIN_CM && g->dist.filt < prev_dist) {
        stop_for(g, R_PROX_01);
    }
}
