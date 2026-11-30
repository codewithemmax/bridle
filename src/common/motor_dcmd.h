/* motor_dcmd.h: QNX devctl command numbers for the gate to motor link (D-32).
 * QNX-only: included by armgate and armsim, never by validate.c or fk.c. */
#ifndef BRIDLE_MOTOR_DCMD_H
#define BRIDLE_MOTOR_DCMD_H

#include <devctl.h>

#include "proto.h"

#define DCMD_MOTOR_XCHG __DIOTF(_DCMD_MISC, MOTOR_DCMD_XCHG, motor_msg_t)
#define DCMD_MOTOR_QUERY __DIOTF(_DCMD_MISC, MOTOR_DCMD_QUERY, motor_msg_t)

#endif /* BRIDLE_MOTOR_DCMD_H */
