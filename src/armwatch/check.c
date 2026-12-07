/* check.c: armwatch's pure checks, moved out of main.c unchanged (U-22). See check.h. */
#include "check.h"

#include <math.h>
#include <stdio.h>

static const float k_lo[LIM_NJOINTS] = {LIM_J0_MIN, LIM_J1_MIN, LIM_J2_MIN, LIM_J3_MIN};
static const float k_hi[LIM_NJOINTS] = {LIM_J0_MAX, LIM_J1_MAX, LIM_J2_MAX, LIM_J3_MAX};


/* Gripper tip height above the floor plane, walking the chain one link at a time (its own
 * formulation; the gate uses fk.c). J1 from horizontal, J2 and J3 relative to the last. */
double tip_z(const float j[LIM_NJOINTS])
{
    static const double len[3] = {GEO_L1, GEO_L2, GEO_L3};
    double z = GEO_SHOULDER_Z;
    double angle = 0.0;
    for (int link = 0; link < 3; link++) {
        angle += (double)j[link + 1] * DEG;
        z += len[link] * sin(angle);
    }
    return z;
}

/* First breach found, or -1. *what gets a short description. */
int breach(const sample_t *s, const sample_t *old, double dt, char *what, size_t size)
{
    for (int k = 0; k < LIM_NJOINTS; k++) {
        float margin = JOINT_MARGIN_DEG + 0.05f;
        if (!isfinite(s->pos[k]) || s->pos[k] < k_lo[k] - margin || s->pos[k] > k_hi[k] + margin) {
            (void)snprintf(what, size, "joint %d at %.1f, limits %.1f to %.1f", k, (double)s->pos[k],
                           (double)k_lo[k], (double)k_hi[k]);
            return k;
        }
    }
    if (old != NULL && dt >= SPEED_MIN_DT_S) {
        for (int k = 0; k < LIM_NJOINTS; k++) {
            double dps = fabs((double)(s->pos[k] - old->pos[k])) / dt;
            if (dps > (double)(LIM_VEL_MAX_DPS * SPEED_FACTOR) + 0.1 / dt) {
                (void)snprintf(what, size, "joint %d moving %.0f deg/s", k, dps);
                return k;
            }
        }
    }
    double z = tip_z(s->pos);
    if (z < (double)(GEO_TABLE_Z - TABLE_MARGIN_M)) {
        (void)snprintf(what, size, "gripper %.3f m high, table plane %.3f m", z, (double)GEO_TABLE_Z);
        return 3;
    }
    return -1;
}
