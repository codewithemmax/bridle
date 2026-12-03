/* motor.c: armgate's link to armsim. devctl on an fd opened O_RDWR on
 * /dev/motor (D-32): one setpoint exchange per tick, and a position query at
 * start so a restarted gate never commands a jump (D-31). */
#define _QNX_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "armgate.h"
#include "motor_dcmd.h"

#define MOTOR_PATH "/dev/motor"
#define MOTOR_WAIT_TRIES 20 /* 20 x 100 ms = 2 s (D-31) */

static int s_fd = -1;

int motor_open(float pos[LIM_NJOINTS], float *grip)
{
    const struct timespec pause = {0, 100 * 1000 * 1000};
    for (int i = 0; i < MOTOR_WAIT_TRIES && s_fd == -1; i++) {
        s_fd = open(MOTOR_PATH, O_RDWR);
        if (s_fd == -1) {
            (void)nanosleep(&pause, NULL);
        }
    }
    if (s_fd == -1) {
        fprintf(stderr, "armgate: open %s: %s (starting in FAULT)\n", MOTOR_PATH, strerror(errno));
        return -1;
    }
    motor_msg_t msg;
    memset(&msg, 0, sizeof(msg));
    int rc = devctl(s_fd, DCMD_MOTOR_QUERY, &msg, sizeof(msg), NULL);
    if (rc != EOK) {
        fprintf(stderr, "armgate: motor query: %s (starting in FAULT)\n", strerror(rc));
        return -1;
    }
    for (int k = 0; k < LIM_NJOINTS; k++) {
        pos[k] = msg.rep.pos[k];
    }
    *grip = msg.rep.grip;
    return 0;
}

int motor_exchange(uint32_t tick, const float sp[LIM_NJOINTS], float grip, motor_reply_t *full,
                   float pos[LIM_NJOINTS], float *grip_out, uint32_t *flags)
{
    if (s_fd == -1) {
        return -1;
    }
    motor_msg_t msg;
    memset(&msg, 0, sizeof(msg));
    msg.sp.tick = tick;
    for (int k = 0; k < LIM_NJOINTS; k++) {
        msg.sp.sp[k] = sp[k];
    }
    msg.sp.grip = grip;
    int rc = devctl(s_fd, DCMD_MOTOR_XCHG, &msg, sizeof(msg), NULL);
    if (rc != EOK) {
        return -1;
    }
    for (int k = 0; k < LIM_NJOINTS; k++) {
        pos[k] = msg.rep.pos[k];
    }
    *grip_out = msg.rep.grip;
    *flags = msg.rep.flags;
    if (full != NULL) {
        *full = msg.rep;
    }
    return 0;
}
