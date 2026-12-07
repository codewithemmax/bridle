/* sensors.c: the two simulated sensors (S4, D-62, context/2 section 6). Simulation only:
 * idealised readings, no real sensor noise model. Called with armsim_t.lock held.
 *   temp_c: a kettle that heats toward the /dev/simctl target (ambient 21 C, tau 1 s)
 *   dist_cm: from the motor's own joint state to her body point (GEO_BODY_*)
 * Both carry a tiny jitter so a healthy reading never repeats exactly (otherwise a cold
 * kettle would trip R-SNS-01), and a sample counter. FREEZE stops value and counter.
 * U-23 (D-77): each reading then goes through sensor_model.c. IDEAL (the default) returns it
 * unchanged; REALISTIC adds illustrative noise, a 100 ms delay and a slow drift. Those numbers
 * are not a model of any specific sensor, and real sensors add more. */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "armsim.h"

#define AMBIENT_C 21.0f
#define TAU_S 1.0
#define DEG (3.14159265358979 / 180.0)
/* REALISTIC profile, illustrative (D-77, owner-approved starting values) */
#define NOISE_TEMP_SIGMA_C 0.3f
#define NOISE_DIST_SIGMA_CM 0.4f
#define NOISE_DELAY_MS 100u
#define NOISE_DRIFT_MAX 0.5f                 /* C or cm */
#define NOISE_DRIFT_RATE_PER_S (0.5f / 60.0f) /* 0.5 C or cm per minute at most */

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
    sensor_model_init(&m->temp_model, NOISE_TEMP_SIGMA_C, NOISE_DELAY_MS, NOISE_DRIFT_MAX, NOISE_DRIFT_RATE_PER_S, 101u);
    sensor_model_init(&m->dist_model, NOISE_DIST_SIGMA_CM, NOISE_DELAY_MS, NOISE_DRIFT_MAX, NOISE_DRIFT_RATE_PER_S, 202u);
    m->noise_profile = 0;
}

void armsim_sensors_update(armsim_t *m)
{
    uint64_t now = armsim_now_ns();
    double dt = (now > m->sens_ns) ? (double)(now - m->sens_ns) / 1e9 : 0.0;
    m->sens_ns = now;
    m->kettle_c += (float)((m->kettle_target - m->kettle_c) * (1.0 - exp(-dt / TAU_S)));
    if (!m->freeze_temp) {
        m->temp_c = sensor_model_apply(&m->temp_model, m->kettle_c + jitter(m), now / 1000000u);
        m->temp_seq++;
    }
    if (!m->freeze_dist) {
        m->dist_cm = sensor_model_apply(&m->dist_model, (float)dist_to_body_cm(m->pos) + jitter(m), now / 1000000u);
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

static int on_off(const char *line, const char *key)
{
    const char *p = strstr(line, key);
    if (p == NULL) {
        return -1;
    }
    p += strlen(key);
    if (strncmp(p, "on", 2) == 0 && (p[2] == '\0' || p[2] == ' ' || p[2] == '\n')) {
        return 1;
    }
    if (strncmp(p, "off", 3) == 0 && (p[3] == '\0' || p[3] == ' ' || p[3] == '\n')) {
        return 0;
    }
    return -2;
}

int armsim_simnoise(armsim_t *m, const char *line)
{
    if (strncmp(line, "SENSORS ", 8) != 0) {
        return -1;
    }
    char prof[16];
    const char *p = strstr(line, "profile=");
    if (p != NULL) {
        if (sscanf(p, "profile=%15s", prof) != 1) {
            return -1;
        }
        int on;
        if (strcmp(prof, "ideal") == 0) {
            on = 0;
        } else if (strcmp(prof, "realistic") == 0) {
            on = 1;
        } else {
            return -1;
        }
        sensor_model_set(&m->temp_model, on, on, on);
        sensor_model_set(&m->dist_model, on, on, on);
        m->noise_profile = on;
        return 0;
    }
    int noise = on_off(line, "noise="), delay = on_off(line, "delay="), drift = on_off(line, "drift=");
    if (noise == -2 || delay == -2 || drift == -2 || (noise < 0 && delay < 0 && drift < 0)) {
        return -1;
    }
    int t = 1, d = 1;
    const char *s = strstr(line, "sensor=");
    if (s != NULL) {
        t = strncmp(s + 7, "temp", 4) == 0 || strncmp(s + 7, "both", 4) == 0;
        d = strncmp(s + 7, "dist", 4) == 0 || strncmp(s + 7, "both", 4) == 0;
        if (!t && !d) {
            return -1;
        }
    }
    if (t) {
        sensor_model_set(&m->temp_model, noise, delay, drift);
    }
    if (d) {
        sensor_model_set(&m->dist_model, noise, delay, drift);
    }
    const sensor_model_t *a = &m->temp_model, *b = &m->dist_model;
    int all_off = !a->noise_on && !a->delay_on && !a->drift_on && !b->noise_on && !b->delay_on && !b->drift_on;
    int all_on = a->noise_on && a->delay_on && a->drift_on && b->noise_on && b->delay_on && b->drift_on;
    m->noise_profile = all_off ? 0 : all_on ? 1 : 2;
    return 0;
}

size_t armsim_simnoise_status(armsim_t *m, char *buf, size_t size)
{
    static const char *names[] = {"ideal", "realistic", "custom"};
    const sensor_model_t *a = &m->temp_model, *b = &m->dist_model;
    int n = snprintf(buf, size,
                     "SENSORS profile=%s temp: noise=%d sigma=%.2f delay=%d %ums drift=%d %.3f dist: noise=%d sigma=%.2f "
                     "delay=%d %ums drift=%d %.3f (illustrative, not a specific sensor)\n",
                     names[m->noise_profile], a->noise_on, (double)a->sigma, a->delay_on, (unsigned)a->delay_ms,
                     a->drift_on, (double)a->drift, b->noise_on, (double)b->sigma, b->delay_on, (unsigned)b->delay_ms,
                     b->drift_on, (double)b->drift);
    return (n > 0 && (size_t)n < size) ? (size_t)n : 0u;
}
