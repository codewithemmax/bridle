/* main.c: armgate entry point. Sets up the gate state in HOLD and serves
 * /dev/arm. The tick thread and watchdog arrive in T-1.8 and T-1.9. */
#define _QNX_SOURCE
#include <stdio.h>

#include "armgate.h"

static armgate_t s_gate;

int main(void)
{
    armgate_init(&s_gate, armgate_now_ms());
    if (armgate_resmgr_run(&s_gate) != 0) {
        fprintf(stderr, "armgate: resource manager failed to start\n");
        return 1;
    }
    return 0;
}
