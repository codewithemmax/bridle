/* xc_gate.c: the gate side of the cross-check. Includes validate.h and fk.h, never check.h. */
#include <stdlib.h>
#include <string.h>

#include "fk.h"
#include "validate.h"
#include "xc.h"

struct xc_gate {
    gate_state_t st;
    unsigned seq;
};

xc_gate_t *xc_gate_new(const float j[4], int hot, unsigned long long ms)
{
    xc_gate_t *g = calloc(1, sizeof(*g));
    gate_init(&g->st, j, ms);
    g->st.mode = MODE_ARMED;
    g->st.hb_seen = 1;
    g->st.last_hb_ms = ms;
    g->st.tokens = LIM_RATE_CAPACITY;
    g->st.last_ms = ms;
    if (hot) {
        g->st.zone_on = 1;
        g->st.zone[0] = GEO_KETTLE_X0;
        g->st.zone[1] = GEO_KETTLE_Z0;
        g->st.zone[2] = GEO_KETTLE_X1;
        g->st.zone[3] = GEO_KETTLE_Z1;
        g->st.temp_c = 60.0f;
    }
    g->seq = 100;
    return g;
}

void xc_gate_free(xc_gate_t *g) { free(g); }
void xc_gate_j(const xc_gate_t *g, float out[4]) { memcpy(out, g->st.j, 4 * sizeof(float)); }
unsigned xc_gate_next_seq(const xc_gate_t *g) { return g->seq + 1u; }

int xc_gate_move(xc_gate_t *g, const char *line, unsigned long long now_ms, char rule[16])
{
    verdict_t v;
    gate_state_t next;
    g->st.last_hb_ms = now_ms;           /* the host's heartbeat, always fresh */
    g->seq++;
    gate_check(&g->st, PATH_CMD, line, now_ms, &v, &next);
    rule[0] = '\0';
    if (!v.ok) {
        g->st = next;                    /* a refusal changes only the rate bucket */
        strncpy(rule, v.rule, 15);
        rule[15] = '\0';
        return 0;
    }
    g->st = next;
    memcpy(g->st.j, v.target, 4 * sizeof(float));    /* assume arrival (the brief) */
    g->st.last_seq = g->seq;
    return 1;
}

void xc_gate_tip(const float j[4], float xyz[3])
{
    vec3_t p = fk_tip(j);
    xyz[0] = p.x; xyz[1] = p.y; xyz[2] = p.z;
}

float xc_gate_head_dist(const float xyz[3])
{
    vec3_t p = {xyz[0], xyz[1], xyz[2]};
    return fk_head_dist(p);
}
