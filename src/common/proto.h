/* proto.h: wire formats shared by the QNX programs (context/2 section 4).
 * Text lines for the /dev/arm files, fixed structs for the gate to motor MsgSend. */
#ifndef BRIDLE_PROTO_H
#define BRIDLE_PROTO_H

#include <stdint.h>

/* Text lines: one command per line, at most 128 bytes without the newline. */
#define PROTO_LINE_MAX 128
#define PROTO_REPLY_MAX 192
#define PROTO_RULE_MAX 16

/* Planner verbs on /dev/arm/cmd (D-18). */
#define VERB_MOVE "MOVE"
#define VERB_GRIP "GRIP"
#define VERB_STOP "STOP"
#define VERB_HB "HB"

/* Plan dry-run on /dev/arm/cmd (U-19, D-72): one line "PLAN <step>;<step>;...", each step
 * a MOVE or GRIP line. Checked on a scratch copy of the gate state; nothing moves. */
#define VERB_PLAN "PLAN"
#define PROTO_PLAN_SEP ';'
#define PROTO_PLAN_MAX_STEPS 12
#define PROTO_PLAN_LINE_MAX 1600 /* bytes without the newline; each step keeps PROTO_LINE_MAX */
#define PROTO_PLAN_REPLY_MAX 224 /* "PLAN rej n=12 step=12 " plus one REJ reply */

/* Operator verbs on /dev/arm/admin. */
#define VERB_RESUME "RESUME"
#define VERB_ESTOP "ESTOP"

/* Gate to motor, sent every tick with devctl(DCMD_MOTOR_XCHG) on an fd opened
 * O_RDWR on /dev/motor (D-32). DCMD_MOTOR_QUERY reads the position without
 * sending a setpoint. The command numbers live in armsim's QNX-side header. */
typedef struct {
    uint32_t tick;
    float sp[4];
    float grip;
} motor_setpoint_t;

/* Motor reply. Sensor fields are filled by armsim from S4 on. */
typedef struct {
    float pos[4];
    float grip;
    uint32_t flags;
    float temp_c;
    uint32_t temp_seq;
    float dist_cm;
    uint32_t dist_seq;
} motor_reply_t;

#define MOTOR_FLAG_BRAKE 0x1u
#define MOTOR_FLAG_MON 0x2u /* braked by armwatch through /dev/motor/brake (S2, R-MON-01) */

/* One buffer carries the setpoint in and the reply out. */
typedef union {
    motor_setpoint_t sp;
    motor_reply_t rep;
} motor_msg_t;

#define MOTOR_DCMD_XCHG 1   /* with _DCMD_MISC and __DIOTF in QNX code */
#define MOTOR_DCMD_QUERY 2
#define MOTOR_SP_EPS_DEG (0.01f) /* brake release: setpoint must equal the held position (D-29) */
/* Brake when the last setpoint is older than 25 ms, checked every 5 ms, so the
 * motor brakes within 30 ms of the last setpoint (context/2 section 7). */
#define MOTOR_BRAKE_MS 25u
#define MOTOR_CHECK_US 5000

#endif /* BRIDLE_PROTO_H */
