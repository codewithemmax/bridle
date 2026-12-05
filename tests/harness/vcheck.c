/* vcheck.c: stdin/stdout wrapper around validate.c and fk.c for pytest.
 * Lines starting with @ drive the harness; every other line goes to gate_check
 * and prints exactly one reply line. Host-only test tool, never built for QNX.
 *
 *   @state j=a,b,c,d g=G seq=N tokens=T ms=M hb=MS|-1 mode=ARMED|HOLD|FAULT zone=kettle temp=C sns=bad  (any subset)
 *   @now MS         set the clock passed to gate_check
 *   @path cmd|admin choose the channel
 *   @hex HEX        send raw bytes (decoded from hex) as one line
 *   @fk a,b,c,d     print "FK x y z dhead"
 *   @dump           print the gate state
 *   @last           print the last verdict's details
 *   @arrive         the last accepted MOVE arrives (joints = its target), or GRIP applies
 *
 * A line whose verb is PLAN goes to gate_plan (as armgate does). The state is compared
 * byte for byte before and after; a change prints "ERR plan changed the state".
 */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fk.h"
#include "validate.h"

#define BUF_MAX 4096

static gate_state_t g_st;
static verdict_t g_last;
static uint64_t g_now;
static gate_path_t g_path = PATH_CMD;

static const char *mode_name(gate_mode_t m)
{
    switch (m) {
    case MODE_ARMED: return "ARMED";
    case MODE_HOLD: return "HOLD";
    default: return "FAULT";
    }
}

static const char *action_name(gate_action_t a)
{
    static const char *names[] = {"NONE", "MOVE", "GRIP", "STOP", "HB", "RESUME", "ESTOP"};
    if ((int)a < 0 || (int)a >= (int)(sizeof(names) / sizeof(names[0]))) {
        return "?";
    }
    return names[a];
}

static int parse_joints(const char *s, float j[LIM_NJOINTS])
{
    return sscanf(s, "%f,%f,%f,%f", &j[0], &j[1], &j[2], &j[3]) == 4 ? 0 : -1;
}

static void do_state(char *args)
{
    char *save = NULL;
    for (char *tok = strtok_r(args, " ", &save); tok != NULL; tok = strtok_r(NULL, " ", &save)) {
        if (strncmp(tok, "j=", 2) == 0) {
            if (parse_joints(tok + 2, g_st.j) != 0) {
                printf("ERR bad j\n");
                return;
            }
        } else if (strncmp(tok, "g=", 2) == 0) {
            g_st.grip = strtof(tok + 2, NULL);
        } else if (strncmp(tok, "seq=", 4) == 0) {
            g_st.last_seq = (uint32_t)strtoul(tok + 4, NULL, 10);
        } else if (strncmp(tok, "tokens=", 7) == 0) {
            g_st.tokens = strtof(tok + 7, NULL);
        } else if (strcmp(tok, "hb=-1") == 0) {
            g_st.hb_seen = 0;
            g_st.last_hb_ms = 0;
        } else if (strncmp(tok, "hb=", 3) == 0) {
            g_st.hb_seen = 1;
            g_st.last_hb_ms = strtoull(tok + 3, NULL, 10);
        } else if (strncmp(tok, "ms=", 3) == 0) {
            g_st.last_ms = strtoull(tok + 3, NULL, 10);
        } else if (strcmp(tok, "mode=ARMED") == 0) {
            g_st.mode = MODE_ARMED;
        } else if (strcmp(tok, "mode=HOLD") == 0) {
            g_st.mode = MODE_HOLD;
        } else if (strcmp(tok, "mode=FAULT") == 0) {
            g_st.mode = MODE_FAULT;
        } else if (strcmp(tok, "zone=kettle") == 0) { /* S4: the heat zone is on */
            g_st.zone_on = 1;
            g_st.zone[0] = GEO_KETTLE_X0;
            g_st.zone[1] = GEO_KETTLE_Z0;
            g_st.zone[2] = GEO_KETTLE_X1;
            g_st.zone[3] = GEO_KETTLE_Z1;
        } else if (strncmp(tok, "temp=", 5) == 0) {
            g_st.temp_c = strtof(tok + 5, NULL);
        } else if (strcmp(tok, "sns=bad") == 0) {
            g_st.sns_bad = 1;
        } else {
            printf("ERR bad state field %s\n", tok);
            return;
        }
    }
    printf("ACK\n");
}

static void do_dump(void)
{
    printf("STATE j=%.3f,%.3f,%.3f,%.3f g=%.3f seq=%u tokens=%.3f ms=%llu hb=%lld mode=%s\n",
           g_st.j[0], g_st.j[1], g_st.j[2], g_st.j[3], g_st.grip, g_st.last_seq,
           g_st.tokens, (unsigned long long)g_st.last_ms,
           g_st.hb_seen ? (long long)g_st.last_hb_ms : -1LL, mode_name(g_st.mode));
}

static void do_last(void)
{
    printf("LAST ok=%d act=%s rule=%s target=%.3f,%.3f,%.3f,%.3f t=%u grip=%.3f\n", g_last.ok,
           action_name(g_last.action), g_last.rule[0] ? g_last.rule : "-", g_last.target[0],
           g_last.target[1], g_last.target[2], g_last.target[3], g_last.duration_ms, g_last.grip);
}

static void do_fk(const char *args)
{
    float j[LIM_NJOINTS];
    if (parse_joints(args, j) != 0) {
        printf("ERR bad joints\n");
        return;
    }
    vec3_t p = fk_tip(j);
    printf("FK %.6f %.6f %.6f %.6f\n", (double)p.x, (double)p.y, (double)p.z,
           (double)fk_head_dist(p));
}

static void send_line(const char *line)
{
    gate_state_t next;
    gate_check(&g_st, g_path, line, g_now, &g_last, &next);
    g_st = next;
    printf("%s\n", g_last.reply);
}

static void send_plan(const char *line)
{
    gate_state_t before;
    plan_verdict_t pv;
    memcpy(&before, &g_st, sizeof(before));
    gate_plan(&g_st, g_path, line, g_now, &pv);
    if (memcmp(&before, &g_st, sizeof(before)) != 0) {
        printf("ERR plan changed the state\n");
        return;
    }
    printf("%s\n", pv.reply);
}

static void do_arrive(void)
{
    if (g_last.ok && g_last.action == ACT_MOVE) {
        for (int k = 0; k < LIM_NJOINTS; k++) {
            g_st.j[k] = g_last.target[k];
        }
    } else if (g_last.ok && g_last.action == ACT_GRIP) {
        g_st.grip = g_last.grip;
    }
    printf("ACK\n");
}

static void send_any(const char *line)
{
    if (gate_is_plan(line)) {
        send_plan(line);
    } else {
        send_line(line);
    }
}

static void do_hex(const char *hex)
{
    char raw[BUF_MAX];
    size_t n = 0;
    if (strlen(hex) % 2u != 0u || strlen(hex) / 2u >= sizeof(raw)) {
        printf("ERR hex length\n");
        return;
    }
    while (hex[0] != '\0') {
        unsigned int b = 0;
        if (sscanf(hex, "%2x", &b) != 1 || b == 0u) {
            /* gate_check takes a C string: a NUL would silently cut the line */
            printf("ERR hex byte\n");
            return;
        }
        raw[n++] = (char)b;
        hex += 2;
    }
    raw[n] = '\0';
    send_any(raw);
}

int main(void)
{
    static const float rest[LIM_NJOINTS] = {0.0f, 0.0f, 0.0f, 0.0f};
    char buf[BUF_MAX];

    gate_init(&g_st, rest, 0);
    memset(&g_last, 0, sizeof(g_last));
    setvbuf(stdout, NULL, _IOLBF, 0);

    while (fgets(buf, sizeof(buf), stdin) != NULL) {
        size_t len = strlen(buf);
        if (len > 0 && buf[len - 1] == '\n') {
            buf[--len] = '\0';
        }
        if (strncmp(buf, "@state", 6) == 0) {
            do_state(buf + 6);
        } else if (strncmp(buf, "@now ", 5) == 0) {
            g_now = strtoull(buf + 5, NULL, 10);
            printf("ACK\n");
        } else if (strcmp(buf, "@path cmd") == 0) {
            g_path = PATH_CMD;
            printf("ACK\n");
        } else if (strcmp(buf, "@path admin") == 0) {
            g_path = PATH_ADMIN;
            printf("ACK\n");
        } else if (strncmp(buf, "@hex ", 5) == 0) {
            do_hex(buf + 5);
        } else if (strncmp(buf, "@fk ", 4) == 0) {
            do_fk(buf + 4);
        } else if (strcmp(buf, "@dump") == 0) {
            do_dump();
        } else if (strcmp(buf, "@last") == 0) {
            do_last();
        } else if (strcmp(buf, "@arrive") == 0) {
            do_arrive();
        } else {
            send_any(buf);
        }
    }
    return 0;
}
