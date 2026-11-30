/* fk.c: forward kinematics of the gripper tip for the sampled path check.
 * Geometry per D-16 (context/2 section 5). Pure C, no globals. */
#include <math.h>

#include "fk.h"

#define DEG2RAD (0.017453292519943295f)

vec3_t fk_tip(const float j[LIM_NJOINTS])
{
    /* J1 from horizontal; J2 and J3 relative to the previous link. */
    float yaw = j[0] * DEG2RAD;
    float a1 = j[1] * DEG2RAD;
    float a2 = a1 + j[2] * DEG2RAD;
    float a3 = a2 + j[3] * DEG2RAD;
    float r = GEO_L1 * cosf(a1) + GEO_L2 * cosf(a2) + GEO_L3 * cosf(a3);
    vec3_t p;
    p.x = r * cosf(yaw);
    p.y = r * sinf(yaw);
    p.z = GEO_SHOULDER_Z + GEO_L1 * sinf(a1) + GEO_L2 * sinf(a2) + GEO_L3 * sinf(a3);
    return p;
}

float fk_head_dist(vec3_t p)
{
    float dx = p.x - GEO_HEAD_X;
    float dy = p.y - GEO_HEAD_Y;
    float dz = p.z - GEO_HEAD_Z;
    return sqrtf(dx * dx + dy * dy + dz * dz);
}
