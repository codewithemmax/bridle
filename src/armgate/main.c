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
