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

/* Operator verbs on /dev/arm/admin. */
#define VERB_RESUME "RESUME"
#define VERB_ESTOP "ESTOP"

/* Gate to motor setpoint, sent every tick. */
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

#endif /* BRIDLE_PROTO_H */
