/* validate.h: the pure gate core. One call checks one line against the rules
 * and returns a verdict plus the next gate state. No I/O, no clock, no globals. */
#ifndef BRIDLE_VALIDATE_H
#define BRIDLE_VALIDATE_H

#include <stdint.h>
#include "limits.h"
#include "proto.h"

typedef enum { PATH_CMD, PATH_ADMIN } gate_path_t;
typedef enum { MODE_ARMED, MODE_HOLD, MODE_FAULT } gate_mode_t;

/* What the accepted line asks armgate to do. */
typedef enum {
    ACT_NONE,   /* refused, or nothing to do */
    ACT_MOVE,   /* start a move to target over duration_ms */
    ACT_GRIP,   /* set grip force */
    ACT_STOP,   /* stop where the arm is */
    ACT_HB,     /* heartbeat: armgate refreshes its watchdog */
    ACT_RESUME, /* operator: leave HOLD */
    ACT_ESTOP   /* operator: stop and go to HOLD */
} gate_action_t;

typedef struct {
    float j[LIM_NJOINTS]; /* current joint angles, degrees */
    float grip;           /* current grip force, newtons */
    uint32_t last_seq;    /* last accepted seq */
    float tokens;         /* rate bucket */
    uint64_t last_ms;     /* time of the last bucket update */
    uint64_t last_hb_ms;  /* time of the last accepted HB */
    int hb_seen;          /* 0 until the first accepted HB */
    gate_mode_t mode;
    /* S4 (D-62). Zero means "trusted, no zone", so older states keep their meaning. */
    int sns_bad;          /* 1 while a sensor reading cannot be trusted (R-SNS-01) */
    int zone_on;          /* 1 while the temperature reading is over LIM_TEMP_MAX_C */
    float zone[4];        /* heat-zone box x0, z0, x1, z1 (metres, side plane) */
    float temp_c;         /* last temperature reading, for the refusal's detail */
} gate_state_t;

typedef struct {
    int ok;
    gate_action_t action;
    char rule[PROTO_RULE_MAX];
    char reply[PROTO_REPLY_MAX];
    float target[LIM_NJOINTS];
    uint32_t duration_ms;
    float grip;
} verdict_t;

/* Check one line (with or without a trailing newline). Always fills *out and
 * *next. On a refusal, next differs from in only in the rate bucket. */
void gate_check(const gate_state_t *in, gate_path_t path, const char *line,
                uint64_t now_ms, verdict_t *out, gate_state_t *next);

/* Plan dry-run (U-19, D-72). The verdict of a whole PLAN line. */
typedef struct {
    int ok;                         /* 1 if every step would be allowed */
    int n;                          /* steps in the plan, 0 if the line itself was refused */
    int step;                       /* 1-based step refused, 0 if none or the whole line */
    char rule[PROTO_RULE_MAX];      /* rule of the refusal, empty when ok */
    char reply[PROTO_PLAN_REPLY_MAX];
} plan_verdict_t;

/* 1 if the line's verb is PLAN (leading spaces allowed), so it goes to gate_plan. */
int gate_is_plan(const char *line);

/* Would the gate allow each step, in order? Runs every step through gate_check() on a
 * scratch copy of *in: after each allowed MOVE the copy's joints become the target and
 * time moves on by t; after each allowed GRIP its grip becomes f. The rate bucket refills
 * with that time; mode, zone and sensor flags stay as they are in *in. Stops at the first
 * refusal. Only on PATH_CMD. *in is never written. A prediction, not a promise: the real
 * lines are checked again on the real state. */
void gate_plan(const gate_state_t *in, gate_path_t path, const char *line, uint64_t now_ms,
               plan_verdict_t *out);

/* Initial state: joints as given, HOLD, full bucket, seq 0. */
void gate_init(gate_state_t *st, const float j[LIM_NJOINTS], uint64_t now_ms);

#endif /* BRIDLE_VALIDATE_H */
