/* main.c: armgate entry point. Sets up the gate state in HOLD, starts the
 * 10 ms tick thread at FIFO 70 and serves /dev/arm. */
#define _QNX_SOURCE
#include <stdio.h>

#include "armgate.h"

static armgate_t s_gate;

int main(void)
{
    armgate_init(&s_gate, armgate_now_ms());
    (void)armgate_log_open(); /* failures are counted, never fatal (D-26) */

    /* Start from where the motor really is, not the rest pose (D-31). */
    float pos[LIM_NJOINTS];
    float grip = 0.0f;
    if (motor_open(pos, &grip) == 0) {
        for (int k = 0; k < LIM_NJOINTS; k++) {
            s_gate.st.j[k] = pos[k];
            s_gate.start[k] = pos[k];
            s_gate.target[k] = pos[k];
        }
        s_gate.st.grip = grip;
        s_gate.grip_target = grip;
        printf("armgate: motor at %.1f,%.1f,%.1f,%.1f\n", (double)pos[0], (double)pos[1],
               (double)pos[2], (double)pos[3]);
    } else {
        armgate_fault(&s_gate, "no-motor");
    }
    if (armgate_tick_start(&s_gate) != 0) {
        fprintf(stderr, "armgate: cannot start the tick thread\n");
        return 1;
    }
    if (armgate_resmgr_run(&s_gate) != 0) {
        fprintf(stderr, "armgate: resource manager failed to start\n");
        return 1;
    }
    return 0;
}
