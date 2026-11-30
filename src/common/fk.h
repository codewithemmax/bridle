/* fk.h: forward kinematics for the gripper tip and the sampled path check
 * geometry (D-16). Pure C, builds on Linux and QNX. */
#ifndef BRIDLE_FK_H
#define BRIDLE_FK_H

#include "limits.h"

typedef struct {
    float x, y, z;
} vec3_t;

/* Gripper tip position in scene metres for joint angles in degrees. */
vec3_t fk_tip(const float j[LIM_NJOINTS]);

/* Distance from p to the head centre, metres. */
float fk_head_dist(vec3_t p);

#endif /* BRIDLE_FK_H */
