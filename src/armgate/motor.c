/* motor.c: the gate's link to the motor. Until armsim exists (U-04) the arm
 * is taken to be exactly where the gate put it (D-27). U-04 replaces this
 * function body with the MsgSend to /dev/motor; nothing else changes. */
#define _QNX_SOURCE
#include "armgate.h"

int motor_exchange(const float sp[LIM_NJOINTS], float grip, float pos[LIM_NJOINTS],
                   float *grip_out)
{
    for (int k = 0; k < LIM_NJOINTS; k++) {
        pos[k] = sp[k];
    }
    *grip_out = grip;
    return 0;
}
