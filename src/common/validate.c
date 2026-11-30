/* validate.c: the pure gate core. Checks one command line against the rules in
 * a fixed order and returns a verdict and the next state. No I/O, no clock. */
#include <stdio.h>
#include <string.h>

#include "validate.h"
#include "rules.h"

void gate_init(gate_state_t *st, const float j[LIM_NJOINTS], uint64_t now_ms)
{
    memset(st, 0, sizeof(*st));
    for (int i = 0; i < LIM_NJOINTS; i++) {
        st->j[i] = j[i];
    }
    st->tokens = LIM_RATE_CAPACITY;
    st->last_ms = now_ms;
    st->mode = MODE_HOLD;
}

void gate_check(const gate_state_t *in, gate_path_t path, const char *line,
                uint64_t now_ms, verdict_t *out, gate_state_t *next)
{
    (void)path;
    (void)line;
    (void)now_ms;
    memset(out, 0, sizeof(*out));
    *next = *in;
    /* Fail closed until the rules are in place. */
    out->ok = 0;
    out->action = ACT_NONE;
    (void)snprintf(out->rule, sizeof(out->rule), "%s", R_FMT_01);
    (void)snprintf(out->reply, sizeof(out->reply), "REJ seq=0 rule=%s msg=\"%s\"",
                   R_FMT_01, MSG_FMT_01);
}
