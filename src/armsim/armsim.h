/* armsim.h: the simulated motor's state, shared by the resource manager and
 * the brake watchdog thread. Every field is guarded by armsim_t.lock. */
#ifndef BRIDLE_ARMSIM_H
#define BRIDLE_ARMSIM_H

#include <pthread.h>
#include <stdint.h>

#include "limits.h"
#include "proto.h"
#include "sensor_model.h"

#define ARMSIM_REST_J {-90.0f, 30.0f, -60.0f, 0.0f}
#define ARMSIM_BRAKE_PRIO 72 /* above the gate tick (70), context/2 section 7 */
#define ARMSIM_CHECK_US MOTOR_CHECK_US

typedef struct {
    pthread_mutex_t lock;
    float pos[LIM_NJOINTS]; /* ideal servo: position = last accepted setpoint (D-31) */
    float grip;
    int braked;             /* starts braked (D-29) */
    uint64_t last_sp_ns;    /* time of the last setpoint, 0 before the first */
    uint32_t tick;          /* gate tick of the last setpoint */
    uint32_t n_sp;          /* setpoints received */
    uint32_t n_brake;       /* brake events */
    int mon;                /* braked by armwatch (S2); cleared with the brake (D-61) */
    uint64_t past_ns;       /* first setpoint past a joint limit since the last release, 0 if none */
    int past_joint;         /* which joint that was (measurement for the S2 demo only) */
    /* S4 simulated sensors (sensors.c) */
    float kettle_c, kettle_target, temp_c, dist_cm;
    uint32_t temp_seq, dist_seq, rng;
    int freeze_temp, freeze_dist;
    uint64_t sens_ns;
    /* U-23 (D-77): optional illustrative noise, delay and drift; IDEAL (all off) by default */
    sensor_model_t temp_model, dist_model;
    int noise_profile;      /* 0 ideal, 1 realistic, 2 custom (effects switched one by one) */
} armsim_t;

uint64_t armsim_now_ns(void);

/* motor.c */
void armsim_init(armsim_t *m);
/* Apply one setpoint and fill the reply. Takes the lock. */
void armsim_exchange(armsim_t *m, const motor_setpoint_t *sp, motor_reply_t *rep);
void armsim_query(armsim_t *m, motor_reply_t *rep);
/* Brake if no setpoint for MOTOR_BRAKE_MS. Takes the lock and reads the clock under it. */
void armsim_check(armsim_t *m);
size_t armsim_snapshot(armsim_t *m, char *buf, size_t size);
int armsim_brake_start(armsim_t *m);
/* armwatch's brake (/dev/motor/brake): brake now and flag it for armgate. Takes the lock. */
void armsim_monitor_brake(armsim_t *m, const char *reason, int joint);

/* sensors.c (S4): caller holds the lock */
void armsim_sensors_init(armsim_t *m);
void armsim_sensors_update(armsim_t *m);
int armsim_simctl(armsim_t *m, const char *line);
/* /dev/simnoise (root only, D-77): "SENSORS profile=ideal|realistic" or any of noise=, delay=,
 * drift= on|off [sensor=temp|dist|both]. 0 on success. */
int armsim_simnoise(armsim_t *m, const char *line);
size_t armsim_simnoise_status(armsim_t *m, char *buf, size_t size);

/* resmgr.c */
int armsim_resmgr_run(armsim_t *m);

#endif /* BRIDLE_ARMSIM_H */
