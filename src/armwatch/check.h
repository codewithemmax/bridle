/* check.h: armwatch's own checks, the pure part (U-22, D-75). Joint limits, joint speed and the
 * table plane, with its OWN tip_z() formulation. context/4 C rule 11: this file and check.c
 * never include validate.h or fk.h, and armwatch never calls the gate. Only limits.h and libc. */
#ifndef BRIDLE_WATCH_CHECK_H
#define BRIDLE_WATCH_CHECK_H

#include <stddef.h>

#include "limits.h"

#define JOINT_MARGIN_DEG 0.1f /* plus 0.05 for the one-decimal MS line; the gate allows 0.001 past (LIM_EPS_DEG) */
#define SPEED_FACTOR 2.0f     /* x the gate's global limit */
#define SPEED_MIN_DT_S 0.030  /* measure speed over at least 30 ms */
#define TABLE_MARGIN_M 0.01f
#define DEG (3.14159265358979 / 180.0)

typedef struct {
    unsigned tick;
    float pos[LIM_NJOINTS];
    int brake;
    int mon;
} sample_t;

/* Gripper tip height above the floor plane, metres. */
double tip_z(const float j[LIM_NJOINTS]);

/* First breach found, or -1. old may be NULL; dt is the seconds since old. *what gets a short
 * description. The joint index returned is the joint at fault (3 for the table plane). */
int breach(const sample_t *s, const sample_t *old, double dt, char *what, size_t size);

#endif /* BRIDLE_WATCH_CHECK_H */
