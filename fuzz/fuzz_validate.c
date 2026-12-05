/* fuzz_validate.c: libFuzzer harness for the gate core (T-6.1, S1). Linux only, never QNX.
 *
 *   clang -g -O1 -fsanitize=fuzzer,address,undefined -iquote src/common \
 *       fuzz/fuzz_validate.c src/common/validate.c src/common/fk.c -lm -o build/host/fuzz
 *
 * The first bytes choose a gate state (within what armgate maintains: joints inside their
 * limits, bucket inside its capacity, time never going backwards) and the path; the rest is
 * the command line. Besides crashes and sanitizer reports, every input checks the contract
 * of validate.h and the safety limits, and aborts on any breach:
 *   - deterministic: the same (state, path, line, ms) gives byte-identical results twice
 *   - reply and rule are NUL-terminated; refused <=> a rule is named
 *   - a refusal changes nothing but the rate bucket (validate.h)
 *   - an accepted MOVE targets joints inside limits.h with a positive duration
 *   - an accepted GRIP stays within the grip limits; the bucket stays within capacity
 * A line whose verb is PLAN goes to gate_plan instead (U-19, D-72), as in armgate:
 *   - deterministic, and the input state is byte for byte the same afterwards
 *   - refused on the admin path; ok <=> no rule; step and n in range
 *   - the same steps sent one by one through gate_check, each move arriving, give OK up
 *     to the refused step and the same reply at it (no second rule implementation) */
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

#include "limits.h"
#include "proto.h"
#include "rules.h"
#include "validate.h"

#define LINE_CAP 2048 /* longer than PROTO_PLAN_LINE_MAX, so over-long lines are covered too */

static const float k_min[LIM_NJOINTS] = {LIM_J0_MIN, LIM_J1_MIN, LIM_J2_MIN, LIM_J3_MIN};
static const float k_max[LIM_NJOINTS] = {LIM_J0_MAX, LIM_J1_MAX, LIM_J2_MAX, LIM_J3_MAX};

static float unit(const uint8_t *p) /* 0..1 from two bytes */
{
    return (float)((unsigned)p[0] | ((unsigned)p[1] << 8)) / 65535.0f;
}

static void check(int cond)
{
    if (!cond) {
        abort(); /* libFuzzer saves the input as a crash */
    }
}

/* Send the plan's steps for real, one by one, from *in at now_ms; each accepted move
 * arrives. Returns the 1-based step of the first refusal (0 if none), its reply in rej. */
static int real_run(const gate_state_t *in, const char *line, uint64_t now_ms, char *rej,
                    size_t rej_size)
{
    gate_state_t s = *in;
    uint64_t t = now_ms;
    const char *p = strstr(line, VERB_PLAN) + 4;
    while (*p == ' ') {
        p++; /* spaces before the first step are not part of it */
    }
    size_t len = strlen(p);
    if (len > 0 && p[len - 1] == '\n') {
        len--;
        if (len > 0 && p[len - 1] == '\r') {
            len--;
        }
    }
    size_t a = 0;
    int step = 0;
    while (a <= len) {
        size_t b = a;
        while (b < len && p[b] != PROTO_PLAN_SEP) {
            b++;
        }
        char buf[PROTO_LINE_MAX + 2];
        size_t sl = (b - a > PROTO_LINE_MAX + 1u) ? PROTO_LINE_MAX + 1u : b - a;
        memcpy(buf, p + a, sl);
        buf[sl] = '\0';
        step++;
        verdict_t v;
        gate_state_t next;
        gate_check(&s, PATH_CMD, buf, t, &v, &next);
        if (!v.ok) {
            (void)snprintf(rej, rej_size, "%s", v.reply);
            return step;
        }
        s = next;
        if (v.action == ACT_MOVE) {
            memcpy(s.j, v.target, sizeof(s.j));
            t += v.duration_ms;
        } else if (v.action == ACT_GRIP) {
            s.grip = v.grip;
        }
        a = b + 1u;
    }
    return 0;
}

static void check_plan(const gate_state_t *in, gate_path_t path, const char *line,
                       uint64_t now_ms)
{
    gate_state_t copy;
    memcpy(&copy, in, sizeof(copy));
    plan_verdict_t p1, p2;
    gate_plan(in, path, line, now_ms, &p1);
    gate_plan(in, path, line, now_ms, &p2);
    check(memcmp(&copy, in, sizeof(copy)) == 0);
    check(memcmp(&p1, &p2, sizeof(p1)) == 0);
    check(memchr(p1.reply, '\0', sizeof(p1.reply)) != NULL);
    check(memchr(p1.rule, '\0', sizeof(p1.rule)) != NULL);
    check((p1.ok == 0) == (p1.rule[0] != '\0'));
    check(p1.n >= 0 && p1.n <= PROTO_PLAN_MAX_STEPS && p1.step >= 0 && p1.step <= p1.n);
    if (path != PATH_CMD) {
        check(!p1.ok);
    }
    if (p1.ok) {
        check(p1.step == 0 && p1.n >= 1);
    }
    if (path != PATH_CMD || p1.n == 0) {
        return; /* the line itself was refused: there are no steps to compare */
    }
    /* Steps that are HB or STOP are refused by the plan and accepted alone: only compare
     * refusals that came from gate_check (any reply not naming the plan-only message). */
    if (!p1.ok && strstr(p1.reply, MSG_PLAN_STEP) != NULL) {
        return;
    }
    char rej[PROTO_REPLY_MAX];
    int k = real_run(in, line, now_ms, rej, sizeof(rej));
    if (p1.ok) {
        check(k == 0);
    } else {
        check(k == p1.step);
        const char *tail = strstr(p1.reply, " step=");
        tail = (tail != NULL) ? strchr(tail + 1, ' ') : NULL;
        check(tail != NULL && strcmp(tail + 1, rej + 4) == 0);
    }
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    enum { HEAD = 24 };
    if (size < HEAD) {
        return 0;
    }
    gate_state_t in;
    memset(&in, 0, sizeof(in));
    for (int k = 0; k < LIM_NJOINTS; k++) {
        in.j[k] = k_min[k] + unit(data + 2 * k) * (k_max[k] - k_min[k]);
    }
    in.grip = unit(data + 8) * LIM_GRIP_MAX_N;
    in.last_seq = (uint32_t)data[10] | ((uint32_t)data[11] << 8);
    in.tokens = unit(data + 12) * LIM_RATE_CAPACITY;
    uint64_t now_ms = 1000000u + ((uint64_t)data[14] << 8 | data[15]);
    in.last_ms = now_ms - (data[16] % 4u) * 500u;
    in.last_hb_ms = now_ms - ((uint64_t)data[17] << 4);
    in.hb_seen = data[18] & 1;
    in.mode = (gate_mode_t)(data[19] % 3u);
    gate_path_t path = (data[20] & 1) ? PATH_ADMIN : PATH_CMD;
    in.sns_bad = data[21] & 1; /* S4 fields */
    in.zone_on = data[22] & 1;
    in.zone[0] = GEO_KETTLE_X0;
    in.zone[1] = GEO_KETTLE_Z0;
    in.zone[2] = GEO_KETTLE_X1;
    in.zone[3] = GEO_KETTLE_Z1;
    in.temp_c = 20.0f + (float)data[23];

    char line[LINE_CAP + 1];
    size_t n = size - HEAD;
    if (n > LINE_CAP) {
        n = LINE_CAP;
    }
    memcpy(line, data + HEAD, n);
    line[n] = '\0'; /* a NUL inside the input just ends the line early, as in armgate */

    if (gate_is_plan(line)) {
        check_plan(&in, path, line, now_ms);
        return 0;
    }

    verdict_t v1, v2;
    gate_state_t n1, n2;
    gate_check(&in, path, line, now_ms, &v1, &n1);
    gate_check(&in, path, line, now_ms, &v2, &n2);

    check(memcmp(&v1, &v2, sizeof(v1)) == 0 && memcmp(&n1, &n2, sizeof(n1)) == 0);
    check(memchr(v1.reply, '\0', sizeof(v1.reply)) != NULL);
    check(memchr(v1.rule, '\0', sizeof(v1.rule)) != NULL);
    check((v1.ok == 0) == (v1.rule[0] != '\0'));
    check(n1.tokens >= 0.0f && n1.tokens <= LIM_RATE_CAPACITY + 1e-3f);

    if (!v1.ok) {
        gate_state_t a = in, b = n1;
        a.tokens = b.tokens = 0.0f;
        a.last_ms = b.last_ms = 0u;
        check(memcmp(&a, &b, sizeof(a)) == 0);
        check(v1.action == ACT_NONE);
    } else if (v1.action == ACT_MOVE) {
        for (int k = 0; k < LIM_NJOINTS; k++) {
            check(isfinite(v1.target[k]) && v1.target[k] >= k_min[k] && v1.target[k] <= k_max[k]);
        }
        check(v1.duration_ms > 0u);
    } else if (v1.action == ACT_GRIP) {
        check(isfinite(v1.grip) && v1.grip >= LIM_GRIP_MIN_N && v1.grip <= LIM_GRIP_MAX_N);
    }
    return 0;
}
