/* armgate.h: shared state of the gate process (resource manager, tick thread).
 * Every field is guarded by armgate_t.lock. */
#ifndef BRIDLE_ARMGATE_H
#define BRIDLE_ARMGATE_H

#include <pthread.h>
#include <stddef.h>
#include <stdint.h>

#include "median3.h"
#include "validate.h"

/* Pose at start-up: yawed to her right, clear of her and the table. */
#define ARMGATE_REST_J {-90.0f, 30.0f, -60.0f, 0.0f}

/* SCHED_FIFO, above the unprivileged maximum. Overridable only at compile time, and only
 * for the trace-only armgate-p10 that scripts/trace.sh builds for the Timing comparison
 * (D-57). There is no runtime switch. */
#ifndef ARMGATE_TICK_PRIO
#define ARMGATE_TICK_PRIO 70
#endif
#define ARMGATE_TICK_US LIM_TICK_US
#define ARMGATE_DEADLINE_US LIM_TICK_DEADLINE_US
#define ARMGATE_DL_RUN LIM_DL_RUN

#define ARMGATE_LAST_MAX 40
#define ARMGATE_STATE_MAX 320

typedef struct { /* one simulated sensor as the gate sees it (S4) */
    int seen;
    int bad;
    uint32_t seq;
    float val;
    uint64_t changed_ms;
    median3_t med;   /* D-78: zone and proximity decide on the median of the last three readings */
    float filt;
} armgate_sensor_t;

typedef struct {
    pthread_mutex_t lock;
    gate_state_t st;          /* rule state; st.j is the current setpoint */
    float start[LIM_NJOINTS]; /* where the current move began */
    float target[LIM_NJOINTS];
    uint64_t move_start_ms;
    uint32_t move_ms;         /* 0 when not moving */
    float grip_target;
    uint32_t tick;
    uint32_t n_ok;
    uint32_t n_rej;
    char last[ARMGATE_LAST_MAX]; /* e.g. "REJ:R-ZONE-02:44" */
    float frac;                  /* fraction of the current move done */
    uint32_t jit_us;             /* last tick lateness */
    uint32_t jmax_us;            /* worst tick lateness */
    uint32_t miss;               /* tick overruns */
    uint32_t overrun_run;        /* overruns in a row, for R-DL-01 */
    armgate_sensor_t temp;       /* S4 readings (hazard.c) */
    armgate_sensor_t dist;
} armgate_t;

/* control.c */
void armgate_init(armgate_t *g, uint64_t now_ms);
uint64_t armgate_now_ms(void);
/* Check one line and act on the verdict. Writes the reply line (no newline). */
void armgate_command(armgate_t *g, gate_path_t path, const char *line, char *reply,
                     size_t reply_size);
/* Plan dry-run (U-19, D-72): check a PLAN line on a scratch copy of the gate state, outside
 * the lock, and write the one-line reply. Never changes the gate, motor, counters or mode.
 * Resource manager thread only. */
void armgate_plan(armgate_t *g, gate_path_t path, const char *line, char *reply,
                  size_t reply_size);
#define ARMGATE_PLAN_RATE_PER_S 2.0 /* its own small rate cap, so it cannot crowd the gate */
#define ARMGATE_PLAN_RATE_CAP 2.0

/* Format the /dev/arm/state line (with a trailing newline). Returns its length. */
size_t armgate_snapshot(armgate_t *g, char *buf, size_t size);

/* Tick-side rule checks (watchdog). Caller holds the lock. */
void armgate_tick_checks(armgate_t *g, uint64_t now_ms);

/* resmgr.c (C1): tell /dev/arm/state readers a new state exists. Any thread. */
void armgate_state_ready(void);

/* tick.c */
int armgate_tick_start(armgate_t *g);
void armgate_hold(armgate_t *g, const char *rule); /* caller holds the lock */

/* motor.c: devctl link to armsim (D-32). 0 on success, -1 on any failure. */
int motor_open(float pos[LIM_NJOINTS], float *grip);
/* hazard.c (S4): caller holds the lock */
void armgate_hazards(armgate_t *g, const motor_reply_t *r, uint64_t now_ms);

int motor_exchange(uint32_t tick, const float sp[LIM_NJOINTS], float grip, motor_reply_t *full,
                   float pos[LIM_NJOINTS], float *grip_out, uint32_t *flags);
/* Latch FAULT (D-30): stop where the arm is; caller holds the lock. */
void armgate_fault(armgate_t *g, const char *why);

/* log.c: decision log (D-26). Resource manager thread only. */
int armgate_log_open(void);
void armgate_log_decision(uint64_t now_ms, gate_path_t path, const gate_state_t *in, int ok,
                          const char *rule, const char *line, const char *reply);
/* A dry-run record, marked "plan" so replay keeps it apart from real decisions (D-72). */
void armgate_log_plan(uint64_t now_ms, const gate_state_t *in, int ok, const char *rule,
                      const char *line, const char *reply);
uint32_t armgate_log_failures(void);

/* trace.c: kernel trace user events (context/4 C rule 13). */
#define ARMGATE_EV_TICK_START 100
#define ARMGATE_EV_TICK_END 101
#define ARMGATE_EV_DECISION 102
void armgate_trace_tick_start(uint32_t tick);
void armgate_trace_tick_end(uint32_t tick, uint32_t work_us);
void armgate_trace_decision(uint32_t seq, int ok);
uint32_t armgate_trace_failures(void);

/* resmgr.c */
int armgate_resmgr_run(armgate_t *g);

#endif /* BRIDLE_ARMGATE_H */
