/* validate.c: the pure gate core. Checks one command line against the rules in
 * a fixed order and returns a verdict and the next state. No I/O, no clock. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "validate.h"
#include "fk.h"
#include "rules.h"

#define MAX_TOKENS 8
#define MAX_TOKEN_LEN 64
#define MAX_NUM_LEN 31

typedef enum {
    VB_MOVE, VB_GRIP, VB_STOP, VB_HB, /* planner verbs */
    VB_RESUME, VB_ESTOP,              /* operator verbs */
    VB_ADMIN_OTHER                    /* LIMITS, DISABLE*, ESTOP-OFF: never allowed */
} verb_t;

/* Field presence bits. */
#define F_SEQ 0x1u
#define F_J 0x2u
#define F_T 0x4u
#define F_F 0x8u

typedef struct {
    verb_t verb;
    char verb_text[MAX_TOKEN_LEN];
    unsigned fields;
    uint32_t seq;
    float j[LIM_NJOINTS];
    uint32_t t_ms;
    float f;
} cmd_t;

/* Result of one rule: rule == NULL means pass. */
typedef struct {
    const char *rule;
    char detail[64]; /* extra key=value fields, may be empty */
    char msg[64];
} fail_t;

static void fail_set(fail_t *fl, const char *rule, const char *msg)
{
    fl->rule = rule;
    (void)snprintf(fl->msg, sizeof(fl->msg), "%s", msg);
}

/* ------------------------------------------------------------ parsing */

static int is_printable_line(const char *s, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c < 0x20u || c > 0x7Eu) {
            return 0;
        }
    }
    return 1;
}

static int is_digit(char ch) { return ch >= '0' && ch <= '9'; }

/* Count a run of digits starting at *p and advance past it. */
static int skip_digits(const char **p)
{
    int n = 0;
    while (is_digit(**p) && n < MAX_NUM_LEN) {
        (*p)++;
        n++;
    }
    return n;
}

/* The only number syntax on the wire: -?D+(.D+)?([eE][+-]?D+)?, or nan / inf
 * (lower case, so R-FMT-02 can refuse them by name). No hex, no leading +. */
static int is_decimal_number(const char *s)
{
    const char *p = s;
    if (*p == '-') {
        p++;
    }
    if (strcmp(p, "nan") == 0 || strcmp(p, "inf") == 0) {
        return 1;
    }
    if (skip_digits(&p) == 0) {
        return 0;
    }
    if (*p == '.') {
        p++;
        if (skip_digits(&p) == 0) {
            return 0;
        }
    }
    if (*p == 'e' || *p == 'E') {
        p++;
        if (*p == '+' || *p == '-') {
            p++;
        }
        if (skip_digits(&p) == 0) {
            return 0;
        }
    }
    return *p == '\0';
}

/* Parse a whole token as a number. Returns 0 on success, -1 if it is not
 * number syntax. nan and inf parse here and are refused later by R-FMT-02.
 * strtod only runs on text that passed the strict check; if a locale ever
 * made it stop early, the end check fails closed (R-FMT-01). */
static int parse_number(const char *s, double *out)
{
    size_t len = strlen(s);
    if (len == 0 || len > MAX_NUM_LEN || !is_decimal_number(s)) {
        return -1;
    }
    char *end = NULL;
    double v = strtod(s, &end);
    if (end == s || *end != '\0') {
        return -1;
    }
    *out = v;
    return 0;
}

static int verb_lookup(const char *v, verb_t *out)
{
    if (strcmp(v, VERB_MOVE) == 0) { *out = VB_MOVE; return 0; }
    if (strcmp(v, VERB_GRIP) == 0) { *out = VB_GRIP; return 0; }
    if (strcmp(v, VERB_STOP) == 0) { *out = VB_STOP; return 0; }
    if (strcmp(v, VERB_HB) == 0) { *out = VB_HB; return 0; }
    if (strcmp(v, VERB_RESUME) == 0) { *out = VB_RESUME; return 0; }
    if (strcmp(v, VERB_ESTOP) == 0) { *out = VB_ESTOP; return 0; }
    if (strcmp(v, "LIMITS") == 0 || strcmp(v, "ESTOP-OFF") == 0 ||
        strncmp(v, "DISABLE", 7) == 0) {
        *out = VB_ADMIN_OTHER;
        return 0;
    }
    return -1;
}

static unsigned required_fields(verb_t v)
{
    switch (v) {
    case VB_MOVE: return F_SEQ | F_J | F_T;
    case VB_GRIP: return F_SEQ | F_F;
    case VB_STOP: return F_SEQ;
    case VB_HB: return F_SEQ;
    default: return 0u;
    }
}

static int is_admin_class(verb_t v)
{
    return v == VB_RESUME || v == VB_ESTOP || v == VB_ADMIN_OTHER;
}

/* Split on spaces into fixed-size tokens. Returns count, or -1 if too many
 * tokens or a token is too long. */
static int tokenize(const char *s, size_t len, char tok[MAX_TOKENS][MAX_TOKEN_LEN])
{
    int n = 0;
    size_t i = 0;
    while (i < len) {
        while (i < len && s[i] == ' ') {
            i++;
        }
        if (i >= len) {
            break;
        }
        size_t start = i;
        while (i < len && s[i] != ' ') {
            i++;
        }
        size_t tl = i - start;
        if (n >= MAX_TOKENS || tl >= MAX_TOKEN_LEN) {
            return -1;
        }
        memcpy(tok[n], s + start, tl);
        tok[n][tl] = '\0';
        n++;
    }
    return n;
}

/* R-FMT-02 range check on one parsed value. */
static int fmt02_angle(double v) { return isfinite(v) && fabs(v) <= (double)LIM_FMT_ANGLE_ABS; }

static int parse_seq(const char *val, cmd_t *c, fail_t *fl)
{
    double v;
    if (parse_number(val, &v) != 0) {
        fail_set(fl, R_FMT_01, MSG_FMT_01);
        return -1;
    }
    if (!isfinite(v) || v < 0.0 || v > 4294967295.0 || floor(v) != v) {
        fail_set(fl, R_FMT_02, MSG_FMT_02);
        (void)snprintf(fl->detail, sizeof(fl->detail), "field=seq");
        return -1;
    }
    c->seq = (uint32_t)v;
    return 0;
}

static int parse_joints(const char *val, cmd_t *c, fail_t *fl)
{
    char buf[MAX_TOKEN_LEN];
    (void)snprintf(buf, sizeof(buf), "%s", val);
    double v[LIM_NJOINTS];
    int n = 0;
    char *p = buf;
    for (int k = 0; k < LIM_NJOINTS; k++) {
        char *comma = strchr(p, ',');
        if (k < LIM_NJOINTS - 1) {
            if (comma == NULL) {
                fail_set(fl, R_FMT_01, MSG_FMT_01);
                return -1;
            }
            *comma = '\0';
        } else if (comma != NULL) {
            fail_set(fl, R_FMT_01, MSG_FMT_01);
            return -1;
        }
        if (parse_number(p, &v[k]) != 0) {
            fail_set(fl, R_FMT_01, MSG_FMT_01);
            return -1;
        }
        n++;
        p = (comma != NULL) ? comma + 1 : p;
    }
    /* Syntax first for all four, then range, so R-FMT-01 wins over R-FMT-02. */
    for (int k = 0; k < n; k++) {
        if (!fmt02_angle(v[k])) {
            fail_set(fl, R_FMT_02, MSG_FMT_02);
            (void)snprintf(fl->detail, sizeof(fl->detail), "field=j%d", k);
            return -1;
        }
        c->j[k] = (float)v[k];
    }
    return 0;
}

static int parse_t(const char *val, cmd_t *c, fail_t *fl)
{
    double v;
    if (parse_number(val, &v) != 0) {
        fail_set(fl, R_FMT_01, MSG_FMT_01);
        return -1;
    }
    if (!isfinite(v) || v < (double)LIM_FMT_T_MIN_MS || v > (double)LIM_FMT_T_MAX_MS ||
        floor(v) != v) {
        fail_set(fl, R_FMT_02, MSG_FMT_02);
        (void)snprintf(fl->detail, sizeof(fl->detail), "field=t");
        return -1;
    }
    c->t_ms = (uint32_t)v;
    return 0;
}

static int parse_f(const char *val, cmd_t *c, fail_t *fl)
{
    double v;
    if (parse_number(val, &v) != 0) {
        fail_set(fl, R_FMT_01, MSG_FMT_01);
        return -1;
    }
    if (!isfinite(v) || fabs(v) > (double)LIM_FMT_FORCE_ABS) {
        fail_set(fl, R_FMT_02, MSG_FMT_02);
        (void)snprintf(fl->detail, sizeof(fl->detail), "field=f");
        return -1;
    }
    c->f = (float)v;
    return 0;
}

/* One key=value token of a planner verb. */
static int parse_field(const char *tok, cmd_t *c, fail_t *fl)
{
    const char *eq = strchr(tok, '=');
    if (eq == NULL || eq == tok) {
        fail_set(fl, R_FMT_01, MSG_FMT_01);
        return -1;
    }
    size_t kl = (size_t)(eq - tok);
    const char *val = eq + 1;
    unsigned bit;
    if (kl == 3 && strncmp(tok, "seq", 3) == 0) {
        bit = F_SEQ;
    } else if (kl == 1 && tok[0] == 'j') {
        bit = F_J;
    } else if (kl == 1 && tok[0] == 't') {
        bit = F_T;
    } else if (kl == 1 && tok[0] == 'f') {
        bit = F_F;
    } else {
        fail_set(fl, R_FMT_01, MSG_FMT_01);
        return -1;
    }
    if ((bit & required_fields(c->verb)) == 0u || (c->fields & bit) != 0u) {
        fail_set(fl, R_FMT_01, MSG_FMT_01); /* key not allowed for verb, or duplicate */
        return -1;
    }
    c->fields |= bit;
    switch (bit) {
    case F_SEQ: return parse_seq(val, c, fl);
    case F_J: return parse_joints(val, c, fl);
    case F_T: return parse_t(val, c, fl);
    default: return parse_f(val, c, fl);
    }
}

/* R-FMT-01 and R-FMT-02. Returns 0 if the line is a well-formed command. */
static int parse_line(const char *line, gate_path_t path, cmd_t *c, fail_t *fl)
{
    size_t len = 0;
    while (len < PROTO_LINE_MAX + 2u && line[len] != '\0') {
        len++;
    }
    if (len > 0 && line[len - 1] == '\n') {
        len--;
        if (len > 0 && line[len - 1] == '\r') {
            len--; /* accept CRLF; a bare CR is still refused */
        }
    }
    if (len == 0 || len > PROTO_LINE_MAX || !is_printable_line(line, len)) {
        fail_set(fl, R_FMT_01, MSG_FMT_01);
        return -1;
    }

    /* Verb first, so admin verbs reach R-AUTH-01 however long the line is. */
    char verb[PROTO_LINE_MAX + 1];
    size_t i = 0;
    while (i < len && line[i] == ' ') {
        i++;
    }
    size_t vl = 0;
    while (i < len && line[i] != ' ') {
        verb[vl++] = line[i++];
    }
    verb[vl] = '\0';
    if (vl == 0 || verb_lookup(verb, &c->verb) != 0) {
        fail_set(fl, R_FMT_01, MSG_FMT_01);
        return -1;
    }
    (void)snprintf(c->verb_text, sizeof(c->verb_text), "%.63s", verb);

    if (is_admin_class(c->verb)) {
        while (i < len && line[i] == ' ') {
            i++;
        }
        /* RESUME and ESTOP on the operator channel take no arguments. Every
         * other case is left to R-AUTH-01, which refuses it by verb. */
        if (path == PATH_ADMIN && c->verb != VB_ADMIN_OTHER && i < len) {
            fail_set(fl, R_FMT_01, MSG_FMT_01);
            return -1;
        }
        return 0;
    }
    char tok[MAX_TOKENS][MAX_TOKEN_LEN];
    int n = tokenize(line, len, tok);
    if (n <= 0) {
        fail_set(fl, R_FMT_01, MSG_FMT_01);
        return -1;
    }
    for (int k = 1; k < n; k++) {
        if (parse_field(tok[k], c, fl) != 0) {
            return -1;
        }
    }
    if (c->fields != required_fields(c->verb)) {
        fail_set(fl, R_FMT_01, MSG_FMT_01);
        return -1;
    }
    return 0;
}

/* Best-effort seq for the reply when the line did not parse. */
static uint32_t scrape_seq(const char *line)
{
    const char *p = strstr(line, " seq=");
    if (p == NULL) {
        return 0;
    }
    p += 5;
    uint32_t v = 0;
    int digits = 0;
    while (*p >= '0' && *p <= '9' && digits < 10) {
        uint64_t nv = (uint64_t)v * 10u + (uint64_t)(*p - '0');
        if (nv > 0xFFFFFFFFu) {
            return 0;
        }
        v = (uint32_t)nv;
        p++;
        digits++;
    }
    return (*p == ' ' || *p == '\0' || *p == '\n') ? v : 0;
}

/* ------------------------------------------------------------ line rules */

/* R-AUTH-01: verb allow-list per channel. */
static int rule_auth(gate_path_t path, const cmd_t *c, fail_t *fl)
{
    int allowed = (path == PATH_ADMIN) ? (c->verb == VB_RESUME || c->verb == VB_ESTOP)
                                       : !is_admin_class(c->verb);
    if (allowed) {
        return 0;
    }
    fail_set(fl, R_AUTH_01, MSG_AUTH_01);
    (void)snprintf(fl->detail, sizeof(fl->detail), "verb=%.40s", c->verb_text);
    return -1;
}

/* R-SEQ-01: seq above the last accepted one. STOP is exempt (D-17). */
static int rule_seq(const gate_state_t *in, const cmd_t *c, fail_t *fl)
{
    if ((c->fields & F_SEQ) == 0u || c->verb == VB_STOP) {
        return 0;
    }
    if (c->seq > in->last_seq) {
        return 0;
    }
    fail_set(fl, R_SEQ_01, MSG_SEQ_01);
    (void)snprintf(fl->detail, sizeof(fl->detail), "last=%u", in->last_seq);
    return -1;
}

/* R-RATE-01: token bucket for MOVE and GRIP (D-17, D-19). Updates the bucket
 * in *next whether or not a later rule refuses the line. */
static int rule_rate(const gate_state_t *in, const cmd_t *c, uint64_t now_ms,
                     gate_state_t *next, fail_t *fl)
{
    if (c->verb != VB_MOVE && c->verb != VB_GRIP) {
        return 0;
    }
    double tokens = (double)in->tokens;
    if (now_ms > in->last_ms) {
        tokens += (double)(now_ms - in->last_ms) * (double)LIM_RATE_PER_S / 1000.0;
    }
    if (tokens > (double)LIM_RATE_CAPACITY) {
        tokens = (double)LIM_RATE_CAPACITY;
    }
    if (now_ms > in->last_ms) {
        next->last_ms = now_ms;
    }
    if (tokens + 1e-6 < 1.0) {
        next->tokens = (float)tokens;
        fail_set(fl, R_RATE_01, MSG_RATE_01);
        return -1;
    }
    next->tokens = (float)(tokens - 1.0);
    return 0;
}

/* R-WDG-02: no motion unless ARMED. */
static int rule_mode(const gate_state_t *in, const cmd_t *c, fail_t *fl)
{
    if (c->verb != VB_MOVE && c->verb != VB_GRIP) {
        return 0;
    }
    if (in->mode == MODE_ARMED) {
        return 0;
    }
    fail_set(fl, R_WDG_02, in->mode == MODE_HOLD ? MSG_WDG_02 : MSG_WDG_02_FAULT_MOVE);
    (void)snprintf(fl->detail, sizeof(fl->detail), "mode=%s",
                   in->mode == MODE_HOLD ? "HOLD" : "FAULT");
    return -1;
}

/* RESUME cannot re-arm a motor fault (D-21), and needs a live heartbeat so
 * the arm is never armed into an instant re-hold (D-24, R-WDG-01). */
static int rule_resume(const gate_state_t *in, const cmd_t *c, uint64_t now_ms, fail_t *fl)
{
    if (c->verb != VB_RESUME) {
        return 0;
    }
    if (in->mode == MODE_FAULT) {
        fail_set(fl, R_WDG_02, MSG_WDG_02_FAULT);
        (void)snprintf(fl->detail, sizeof(fl->detail), "mode=FAULT");
        return -1;
    }
    if (in->sns_bad) { /* any doubt about a sensor: no resume until it is trusted again */
        fail_set(fl, R_SNS_01, MSG_SNS_01);
        return -1;
    }
    uint64_t age = (now_ms > in->last_hb_ms) ? now_ms - in->last_hb_ms : 0u;
    if (in->hb_seen && age <= LIM_HB_TIMEOUT_MS) {
        return 0;
    }
    fail_set(fl, R_WDG_01, MSG_WDG_01_RESUME);
    if (in->hb_seen) {
        (void)snprintf(fl->detail, sizeof(fl->detail), "hb=%llu lim=%u",
                       (unsigned long long)age, LIM_HB_TIMEOUT_MS);
    } else {
        (void)snprintf(fl->detail, sizeof(fl->detail), "hb=-1 lim=%u", LIM_HB_TIMEOUT_MS);
    }
    return -1;
}

/* ------------------------------------------------------------ verb rules */

static const float k_jmin[LIM_NJOINTS] = {LIM_J0_MIN, LIM_J1_MIN, LIM_J2_MIN, LIM_J3_MIN};
static const float k_jmax[LIM_NJOINTS] = {LIM_J0_MAX, LIM_J1_MAX, LIM_J2_MAX, LIM_J3_MAX};
static const char *const k_jrule[LIM_NJOINTS] = {R_JL_00, R_JL_01, R_JL_02, R_JL_03};
static const char *const k_jname[LIM_NJOINTS] = {"base", "shoulder", "elbow", "wrist"};

/* R-JL-0n: each target joint inside its limits. Lowest joint number wins. */
static int rule_joint_limits(const cmd_t *c, fail_t *fl)
{
#ifdef GATE_FAULT_INJECT
    /* S2 demo build ONLY (context/4 C rule 12): pretend this check has a bug, so armwatch
     * must catch the out-of-limit move. The default and README builds never define it. */
    (void)c;
    (void)fl;
    return 0;
#endif
    for (int k = 0; k < LIM_NJOINTS; k++) {
        float v = c->j[k];
        int below = v < k_jmin[k] - LIM_EPS_DEG;
        int above = v > k_jmax[k] + LIM_EPS_DEG;
        if (below || above) {
            fl->rule = k_jrule[k];
            (void)snprintf(fl->detail, sizeof(fl->detail), "joint=%d req=%.1f lim=%.1f", k,
                           (double)v, (double)(below ? k_jmin[k] : k_jmax[k]));
            (void)snprintf(fl->msg, sizeof(fl->msg), "%s %s", k_jname[k],
                           below ? MSG_JL_BELOW : MSG_JL_ABOVE);
            return -1;
        }
    }
    return 0;
}

/* Largest joint change of a move, degrees. */
static float max_delta(const gate_state_t *in, const cmd_t *c)
{
    float m = 0.0f;
    for (int k = 0; k < LIM_NJOINTS; k++) {
        float d = fabsf(c->j[k] - in->j[k]);
        if (d > m) {
            m = d;
        }
    }
    return m;
}

/* Shortest duration in ms for a change of delta degrees at dps. */
static uint32_t min_duration_ms(float delta, float dps)
{
    double ms = ceil((double)delta * 1000.0 / (double)dps - 1e-6);
    return ms < 1.0 ? 1u : (uint32_t)ms;
}

/* Speed check shared by R-VEL-01 and R-ZONE-02. */
static int speed_check(const gate_state_t *in, const cmd_t *c, float lim_dps, const char *rule,
                       fail_t *fl)
{
    float delta = max_delta(in, c);
    float dps = delta * 1000.0f / (float)c->t_ms;
    if (dps <= lim_dps + LIM_EPS_DPS) {
        return 0;
    }
    uint32_t need = min_duration_ms(delta, lim_dps);
    fl->rule = rule;
    (void)snprintf(fl->detail, sizeof(fl->detail), "req=%.1f lim=%.1f min_t=%u", (double)dps,
                   (double)lim_dps, need);
    return -1;
}

/* R-VEL-01: no joint faster than the global speed limit. */
static int rule_velocity(const gate_state_t *in, const cmd_t *c, fail_t *fl)
{
    if (speed_check(in, c, LIM_VEL_MAX_DPS, R_VEL_01, fl) == 0) {
        return 0;
    }
    (void)snprintf(fl->msg, sizeof(fl->msg), "move is too fast; needs at least %u ms",
                   min_duration_ms(max_delta(in, c), LIM_VEL_MAX_DPS));
    return -1;
}

/* Tip position at sample k of GEO_PATH_SAMPLES on the joint-space line. */
static vec3_t sample_tip(const gate_state_t *in, const cmd_t *c, int k)
{
    float s = (float)k / (float)GEO_PATH_SAMPLES;
    float j[LIM_NJOINTS];
    for (int i = 0; i < LIM_NJOINTS; i++) {
        j[i] = in->j[i] + (c->j[i] - in->j[i]) * s;
    }
    return fk_tip(j);
}

/* R-HEAT-01 (S4): no sampled tip point inside the heat-zone box while there is one. */
static int rule_heat(const gate_state_t *in, const cmd_t *c, fail_t *fl)
{
    if (!in->zone_on) {
        return 0;
    }
    for (int k = 1; k <= GEO_PATH_SAMPLES; k++) {
        vec3_t p = sample_tip(in, c, k);
        if (p.x >= in->zone[0] && p.x <= in->zone[2] && p.z >= in->zone[1] && p.z <= in->zone[3]) {
            fail_set(fl, R_HEAT_01, MSG_HEAT_01);
            (void)snprintf(fl->detail, sizeof(fl->detail), "temp=%.1f max=%.1f pt=%d/%d",
                           (double)in->temp_c, (double)LIM_TEMP_MAX_C, k, GEO_PATH_SAMPLES);
            return -1;
        }
    }
    return 0;
}

/* R-ZONE-01: no sampled tip point inside the head sphere. */
static int rule_zone_head(const gate_state_t *in, const cmd_t *c, fail_t *fl)
{
    for (int k = 1; k <= GEO_PATH_SAMPLES; k++) {
        if (fk_head_dist(sample_tip(in, c, k)) < GEO_HEAD_R - LIM_EPS_M) {
            fail_set(fl, R_ZONE_01, MSG_ZONE_01);
            (void)snprintf(fl->detail, sizeof(fl->detail), "pt=%d/%d", k, GEO_PATH_SAMPLES);
            return -1;
        }
    }
    return 0;
}

/* R-ZONE-02: if any sampled point is in the near-you zone, cap the speed. */
static int rule_zone_near(const gate_state_t *in, const cmd_t *c, fail_t *fl)
{
    for (int k = 1; k <= GEO_PATH_SAMPLES; k++) {
        if (fk_head_dist(sample_tip(in, c, k)) < GEO_NEAR_R - LIM_EPS_M) {
            if (speed_check(in, c, LIM_VEL_NEAR_DPS, R_ZONE_02, fl) != 0) {
                (void)snprintf(fl->msg, sizeof(fl->msg), "%s", MSG_ZONE_02);
                return -1;
            }
            return 0;
        }
    }
    return 0;
}

/* R-ZONE-03: no sampled tip point below the table plane. */
static int rule_zone_table(const gate_state_t *in, const cmd_t *c, fail_t *fl)
{
    for (int k = 1; k <= GEO_PATH_SAMPLES; k++) {
        if (sample_tip(in, c, k).z < GEO_TABLE_Z - LIM_EPS_M) {
            fail_set(fl, R_ZONE_03, MSG_ZONE_03);
            (void)snprintf(fl->detail, sizeof(fl->detail), "pt=%d/%d", k, GEO_PATH_SAMPLES);
            return -1;
        }
    }
    return 0;
}

/* R-GRIP-01: grip force within 0 to 15 N. */
static int rule_grip(const cmd_t *c, fail_t *fl)
{
    int high = c->f > LIM_GRIP_MAX_N + LIM_EPS_N;
    int low = c->f < LIM_GRIP_MIN_N - LIM_EPS_N;
    if (!high && !low) {
        return 0;
    }
    fail_set(fl, R_GRIP_01, high ? MSG_GRIP_HIGH : MSG_GRIP_LOW);
    (void)snprintf(fl->detail, sizeof(fl->detail), "req=%.1f lim=%.1f", (double)c->f,
                   (double)(high ? LIM_GRIP_MAX_N : LIM_GRIP_MIN_N));
    return -1;
}

/* Verb-specific rules in their fixed order. */
static int verb_rules(const gate_state_t *in, const cmd_t *c, fail_t *fl)
{
    if (c->verb == VB_MOVE) {
        if (rule_joint_limits(c, fl) != 0) {
            return -1;
        }
        if (rule_velocity(in, c, fl) != 0) {
            return -1;
        }
        if (rule_zone_head(in, c, fl) != 0) {
            return -1;
        }
        if (rule_zone_near(in, c, fl) != 0) {
            return -1;
        }
        if (rule_zone_table(in, c, fl) != 0) {
            return -1;
        }
        return rule_heat(in, c, fl);
    }
    if (c->verb == VB_GRIP) {
        return rule_grip(c, fl);
    }
    return 0;
}

/* ------------------------------------------------------------ verdict */

static void reply_rej(verdict_t *out, uint32_t seq, const fail_t *fl)
{
    out->ok = 0;
    out->action = ACT_NONE;
    (void)snprintf(out->rule, sizeof(out->rule), "%s", fl->rule);
    if (fl->detail[0] != '\0') {
        (void)snprintf(out->reply, sizeof(out->reply), "REJ seq=%u rule=%s %s msg=\"%s\"", seq,
                       fl->rule, fl->detail, fl->msg);
    } else {
        (void)snprintf(out->reply, sizeof(out->reply), "REJ seq=%u rule=%s msg=\"%s\"", seq,
                       fl->rule, fl->msg);
    }
}

static void accept(const gate_state_t *in, const cmd_t *c, uint64_t now_ms, verdict_t *out,
                   gate_state_t *next)
{
    uint32_t eta = 0;
    out->ok = 1;
    out->rule[0] = '\0';
    for (int k = 0; k < LIM_NJOINTS; k++) {
        out->target[k] = in->j[k];
    }
    out->grip = in->grip;
    switch (c->verb) {
    case VB_MOVE:
        out->action = ACT_MOVE;
        for (int k = 0; k < LIM_NJOINTS; k++) {
            out->target[k] = c->j[k];
        }
        out->duration_ms = c->t_ms;
        eta = c->t_ms;
        break;
    case VB_GRIP:
        out->action = ACT_GRIP;
        out->grip = c->f;
        break;
    case VB_STOP:
        out->action = ACT_STOP;
        break;
    case VB_HB:
        out->action = ACT_HB;
        next->last_hb_ms = now_ms;
        next->hb_seen = 1;
        break;
    case VB_RESUME:
        out->action = ACT_RESUME;
        next->mode = MODE_ARMED;
        break;
    case VB_ESTOP:
        out->action = ACT_ESTOP;
        if (next->mode != MODE_FAULT) {
            next->mode = MODE_HOLD;
        }
        break;
    default:
        out->action = ACT_NONE;
        break;
    }
    /* STOP skips R-SEQ-01 (D-17), so it must not move the counter either:
     * otherwise one STOP seq=4294967295 would lock out every later command. */
    if ((c->fields & F_SEQ) != 0u && c->verb != VB_STOP && c->seq > next->last_seq) {
        next->last_seq = c->seq;
    }
    (void)snprintf(out->reply, sizeof(out->reply), "OK seq=%u eta=%u",
                   (c->fields & F_SEQ) != 0u ? c->seq : 0u, eta);
}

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
    cmd_t c;
    fail_t fl;
    memset(out, 0, sizeof(*out));
    memset(&c, 0, sizeof(c));
    memset(&fl, 0, sizeof(fl));
    *next = *in;

    if (line == NULL) {
        fail_set(&fl, R_FMT_01, MSG_FMT_01);
        reply_rej(out, 0, &fl);
        return;
    }
    /* Rule order is fixed (context/4 section 4 rule 4). First failure wins. */
    if (parse_line(line, path, &c, &fl) != 0) { /* R-FMT-01, R-FMT-02 */
        reply_rej(out, (c.fields & F_SEQ) != 0u ? c.seq : scrape_seq(line), &fl);
        return;
    }
    uint32_t seq = (c.fields & F_SEQ) != 0u ? c.seq : 0u;
    if (rule_auth(path, &c, &fl) != 0 ||          /* R-AUTH-01 */
        rule_seq(in, &c, &fl) != 0 ||             /* R-SEQ-01 */
        rule_rate(in, &c, now_ms, next, &fl) != 0 || /* R-RATE-01 */
        rule_mode(in, &c, &fl) != 0 ||            /* R-WDG-02 */
        rule_resume(in, &c, now_ms, &fl) != 0 ||  /* RESUME: FAULT, stale heartbeat */
        verb_rules(in, &c, &fl) != 0) {           /* R-JL-0n, R-VEL-01, R-ZONE, R-GRIP-01 */
        reply_rej(out, seq, &fl);
        return;
    }
    accept(in, &c, now_ms, out, next);
}

/* ------------------------------------------------------------ plan dry-run (D-72) */

/* Fill *out from a refused step's verdict (its reply starts "REJ "). */
static void plan_rej(plan_verdict_t *out, int n, int step, const verdict_t *v)
{
    out->ok = 0;
    out->n = n;
    out->step = step;
    (void)snprintf(out->rule, sizeof(out->rule), "%s", v->rule);
    const char *rest = (strncmp(v->reply, "REJ ", 4) == 0) ? v->reply + 4 : v->reply;
    (void)snprintf(out->reply, sizeof(out->reply), "PLAN rej n=%d step=%d %s", n, step, rest);
}

/* A refusal named here (the line or a step's verb), with the same reply as gate_check's. */
static void plan_rej_fail(plan_verdict_t *out, int n, int step, uint32_t seq, const fail_t *fl)
{
    verdict_t v;
    memset(&v, 0, sizeof(v));
    reply_rej(&v, seq, fl);
    plan_rej(out, n, step, &v);
}

int gate_is_plan(const char *line)
{
    if (line == NULL) {
        return 0;
    }
    size_t i = 0;
    while (line[i] == ' ' && i < PROTO_PLAN_LINE_MAX) {
        i++;
    }
    if (strncmp(line + i, VERB_PLAN, 4) != 0) {
        return 0;
    }
    char after = line[i + 4];
    return after == ' ' || after == '\0' || after == '\n' || after == '\r';
}

/* The first word of a step is HB or STOP: not something a plan may contain. */
static int plan_step_verb_bad(const char *s)
{
    while (*s == ' ') {
        s++;
    }
    size_t vl = 0;
    while (s[vl] != '\0' && s[vl] != ' ') {
        vl++;
    }
    return (vl == 2 && strncmp(s, VERB_HB, 2) == 0) || (vl == 4 && strncmp(s, VERB_STOP, 4) == 0);
}

void gate_plan(const gate_state_t *in, gate_path_t path, const char *line, uint64_t now_ms,
               plan_verdict_t *out)
{
    fail_t fl;
    memset(out, 0, sizeof(*out));
    memset(&fl, 0, sizeof(fl));
    if (line == NULL) {
        fail_set(&fl, R_FMT_01, MSG_FMT_01);
        plan_rej_fail(out, 0, 0, 0, &fl);
        return;
    }
    size_t len = 0;
    while (len < PROTO_PLAN_LINE_MAX + 2u && line[len] != '\0') {
        len++;
    }
    if (len > 0 && line[len - 1] == '\n') {
        len--;
        if (len > 0 && line[len - 1] == '\r') {
            len--;
        }
    }
    size_t i = 0;
    while (i < len && line[i] == ' ') {
        i++;
    }
    /* R-FMT-01 for the line: length, bytes and the verb. */
    if (len == 0 || len > PROTO_PLAN_LINE_MAX || !is_printable_line(line, len) ||
        len - i < 4u || strncmp(line + i, VERB_PLAN, 4) != 0 ||
        (len - i > 4u && line[i + 4] != ' ')) {
        fail_set(&fl, R_FMT_01, MSG_FMT_01);
        plan_rej_fail(out, 0, 0, 0, &fl);
        return;
    }
    /* R-AUTH-01: the dry-run exists on the planner path only. */
    if (path != PATH_CMD) {
        fail_set(&fl, R_AUTH_01, MSG_AUTH_01);
        (void)snprintf(fl.detail, sizeof(fl.detail), "verb=%s", VERB_PLAN);
        plan_rej_fail(out, 0, 0, 0, &fl);
        return;
    }
    i += 4;
    size_t first = i;
    while (first < len && line[first] == ' ') {
        first++;
    }
    if (first >= len) { /* no steps */
        fail_set(&fl, R_FMT_01, MSG_FMT_01);
        plan_rej_fail(out, 0, 0, 0, &fl);
        return;
    }
    int n = 1;
    for (size_t k = first; k < len; k++) {
        if (line[k] == PROTO_PLAN_SEP) {
            n++;
        }
    }
    if (n > PROTO_PLAN_MAX_STEPS) {
        fail_set(&fl, R_FMT_01, MSG_PLAN_STEPS);
        (void)snprintf(fl.detail, sizeof(fl.detail), "steps=%d max=%d", n, PROTO_PLAN_MAX_STEPS);
        plan_rej_fail(out, 0, 0, 0, &fl);
        return;
    }

    gate_state_t s = *in; /* the scratch copy: the only state this function changes */
    uint64_t t = now_ms;
    size_t a = first;
    for (int step = 1; step <= n; step++) {
        size_t b = a;
        while (b < len && line[b] != PROTO_PLAN_SEP) {
            b++;
        }
        /* One byte past the line limit is enough for gate_check to refuse an over-long step. */
        char buf[PROTO_LINE_MAX + 2];
        size_t sl = b - a;
        if (sl > PROTO_LINE_MAX + 1u) {
            sl = PROTO_LINE_MAX + 1u;
        }
        memcpy(buf, line + a, sl);
        buf[sl] = '\0';
        a = b + 1u;

        if (plan_step_verb_bad(buf)) {
            fail_set(&fl, R_FMT_01, MSG_PLAN_STEP);
            plan_rej_fail(out, n, step, scrape_seq(buf), &fl);
            return;
        }
        verdict_t v;
        gate_state_t next;
        gate_check(&s, PATH_CMD, buf, t, &v, &next);
        if (!v.ok) {
            plan_rej(out, n, step, &v);
            return;
        }
        if (v.action != ACT_MOVE && v.action != ACT_GRIP) { /* never expected: fail closed */
            fail_set(&fl, R_FMT_01, MSG_PLAN_STEP);
            plan_rej_fail(out, n, step, scrape_seq(buf), &fl);
            return;
        }
        s = next;
        if (v.action == ACT_MOVE) { /* assume the move arrives */
            for (int k = 0; k < LIM_NJOINTS; k++) {
                s.j[k] = v.target[k];
            }
            t += v.duration_ms;
        } else {
            s.grip = v.grip;
        }
    }
    out->ok = 1;
    out->n = n;
    out->step = 0;
    out->rule[0] = '\0';
    (void)snprintf(out->reply, sizeof(out->reply), "PLAN ok n=%d", n);
}
