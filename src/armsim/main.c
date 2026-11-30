/* main.c: armsim entry point. Starts the motor braked at the rest pose, runs
 * the 30 ms brake watchdog at FIFO 72 and serves /dev/motor. */
#define _QNX_SOURCE
#include <stdio.h>

#include "armsim.h"

static armsim_t s_sim;

int main(void)
{
    armsim_init(&s_sim);
    if (armsim_brake_start(&s_sim) != 0) {
        fprintf(stderr, "armsim: cannot start the brake watchdog\n");
        return 1;
    }
    if (armsim_resmgr_run(&s_sim) != 0) {
        fprintf(stderr, "armsim: resource manager failed to start\n");
        return 1;
    }
    return 0;
}
