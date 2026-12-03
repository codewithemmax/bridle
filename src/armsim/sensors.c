/* sensors.c: the two simulated sensors (S4, D-62, context/2 section 6). Simulation only:
 * idealised readings, no real sensor noise model. Called with armsim_t.lock held.
 *   temp_c: a kettle that heats toward the /dev/simctl target (ambient 21 C, tau 1 s)
 *   dist_cm: from the motor's own joint state to her body point (GEO_BODY_*)
 * Both carry a tiny jitter so a healthy reading never repeats exactly (otherwise a cold
 * kettle would trip R-SNS-01), and a sample counter. FREEZE stops value and counter. */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "armsim.h"

#define AMBIENT_C 21.0f
#define TAU_S 1.0
#define DEG (3.14159265358979 / 180.0)

static float jitter(armsim_t *m)
{
    m->rng = m->rng * 1103515245u + 12345u;
    return ((float)((m->rng >> 16) & 0x7FFFu) / 32767.0f - 0.5f) * 0.04f; /* +-0.02 */
}

static double dist_to_body_cm(const float j[LIM_NJOINTS])
{
    double y = j[0] * DEG, a1 = j[1] * DEG, a2 = a1 + j[2] * DEG, a3 = a2 + j[3] * DEG;
    double r = GEO_L1 * cos(a1) + GEO_L2 * cos(a2) + GEO_L3 * cos(a3);
    double dx = r * cos(y) - GEO_BODY_X, dy = r * sin(y) - GEO_BODY_Y;
    double dz = GEO_SHOULDER_Z + GEO_L1 * sin(a1) + GEO_L2 * sin(a2) + GEO_L3 * sin(a3) - GEO_BODY_Z;
    return sqrt(dx * dx + dy * dy + dz * dz) * 100.0;
}

void armsim_sensors_init(armsim_t *m)
{
    m->kettle_c = AMBIENT_C;
    m->kettle_target = AMBIENT_C;
    m->rng = 2026u;
    m->sens_ns = armsim_now_ns();
}

void armsim_sensors_update(armsim_t *m)
{
    uint64_t now = armsim_now_ns();
    double dt = (now > m->sens_ns) ? (double)(now - m->sens_ns) / 1e9 : 0.0;
    m->sens_ns = now;
    m->kettle_c += (float)((m->kettle_target - m->kettle_c) * (1.0 - exp(-dt / TAU_S)));
    if (!m->freeze_temp) {
        m->temp_c = m->kettle_c + jitter(m);
        m->temp_seq++;
    }
    if (!m->freeze_dist) {
        m->dist_cm = (float)dist_to_body_cm(m->pos) + jitter(m);
        m->dist_seq++;
    }
}

int armsim_simctl(armsim_t *m, const char *line)
{
    float t;
    char which[8];
    int rc = 0;
    if (sscanf(line, "KETTLE temp=%f", &t) == 1 && t >= 0.0f && t <= 120.0f) {
        m->kettle_target = t;
    } else if (sscanf(line, "FREEZE sensor=%7s", which) == 1 && strcmp(which, "temp") == 0) {
        m->freeze_temp = 1;
    } else if (sscanf(line, "FREEZE sensor=%7s", which) == 1 && strcmp(which, "dist") == 0) {
        m->freeze_dist = 1;
    } else if (sscanf(line, "UNFREEZE sensor=%7s", which) == 1 && strcmp(which, "temp") == 0) {
        m->freeze_temp = 0;
    } else if (sscanf(line, "UNFREEZE sensor=%7s", which) == 1 && strcmp(which, "dist") == 0) {
        m->freeze_dist = 0;
    } else {
        rc = -1;
    }
    return rc;
}
