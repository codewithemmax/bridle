/* sensor_model.c: see sensor_model.h. Illustrative only; IDEAL (all off) is the default. */
#include "sensor_model.h"

#include <string.h>

static float u01(uint32_t *rng)
{
    *rng = *rng * 1103515245u + 12345u;     /* the same LCG as sensors.c, its own state */
    return (float)((*rng >> 8) & 0xFFFFFFu) / 16777216.0f;
}

float sensor_model_gauss(uint32_t *rng)
{
    float s = 0.0f;
    for (int i = 0; i < 12; i++) {
        s += u01(rng);
    }
    return s - 6.0f;                        /* mean 0, variance 12 x 1/12 = 1 */
}

void sensor_model_init(sensor_model_t *m, float sigma, uint32_t delay_ms, float drift_max,
                       float drift_rate_per_s, uint32_t seed)
{
    memset(m, 0, sizeof(*m));
    m->sigma = sigma;
    m->delay_ms = delay_ms > SENSOR_DELAY_MAX_MS ? SENSOR_DELAY_MAX_MS : delay_ms;
    m->drift_max = drift_max;
    m->drift_rate_per_s = drift_rate_per_s;
    m->rng = seed;
}

void sensor_model_set(sensor_model_t *m, int noise, int delay, int drift)
{
    if (noise >= 0) {
        m->noise_on = noise != 0;
    }
    if (delay >= 0) {
        m->delay_on = delay != 0;
    }
    if (drift >= 0) {
        m->drift_on = drift != 0;
        if (!m->drift_on) {
            m->drift = 0.0f;
            m->drift_v = 0.0f;
        }
    }
}

static void drift_step(sensor_model_t *m, float dt)
{
    /* the drift's speed wanders slowly, never above the rate; the drift reflects at its bound */
    float r = m->drift_rate_per_s;
    m->drift_v += (u01(&m->rng) * 2.0f - 1.0f) * r * dt * 0.2f;
    if (m->drift_v > r) {
        m->drift_v = r;
    } else if (m->drift_v < -r) {
        m->drift_v = -r;
    }
    m->drift += m->drift_v * dt;
    if (m->drift > m->drift_max) {
        m->drift = m->drift_max;
        m->drift_v = -m->drift_v;
    } else if (m->drift < -m->drift_max) {
        m->drift = -m->drift_max;
        m->drift_v = -m->drift_v;
    }
}

float sensor_model_apply(sensor_model_t *m, float truth, uint64_t now_ms)
{
    float dt = (m->started && now_ms > m->last_ms) ? (float)(now_ms - m->last_ms) / 1000.0f : 0.0f;
    if (dt > 1.0f) {
        dt = 1.0f;                          /* a long gap (QEMU stall) is not a long drift */
    }
    m->started = 1;
    m->last_ms = now_ms;
    float v = truth;
    if (m->drift_on) {
        drift_step(m, dt);
        v += m->drift;
    }
    if (m->noise_on) {
        v += m->sigma * sensor_model_gauss(&m->rng);
    }
    /* the history is kept even with the delay off, so switching it on uses real readings */
    m->t[m->head] = now_ms;
    m->v[m->head] = v;
    m->head = (m->head + 1u) % SENSOR_RING;
    if (m->count < SENSOR_RING) {
        m->count++;
    }
    if (!m->delay_on) {
        return v;
    }
    /* newest reading at least delay_ms old; the oldest kept if none is that old yet */
    uint32_t idx = (m->head + SENSOR_RING - m->count) % SENSOR_RING;
    for (uint32_t k = 1; k <= m->count; k++) {
        uint32_t i = (m->head + SENSOR_RING - k) % SENSOR_RING;
        if (now_ms >= m->t[i] && now_ms - m->t[i] >= m->delay_ms) {
            idx = i;
            break;
        }
    }
    return m->v[idx];
}
