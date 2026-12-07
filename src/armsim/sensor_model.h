/* sensor_model.h: an optional, illustrative noise model for armsim's two simulated sensors
 * (U-23, D-77). PURE: no I/O, no clock, no globals; the caller passes the time.
 *
 * ILLUSTRATIVE ONLY. These numbers are not a model of any specific sensor, and real sensors
 * add more (outliers, dropouts, quantisation, temperature effects, cross-talk). The default is
 * IDEAL: every effect off, and sensor_model_apply() returns its input bit for bit, so armsim
 * behaves exactly as before this file existed.
 *
 * Three effects, each switched on its own (/dev/simnoise, root only):
 *   noise  roughly Gaussian: the sum of 12 uniform draws from an LCG, minus 6, times sigma
 *   delay  a ring buffer: the reading given out is the newest one at least delay_ms old
 *   drift  a slow bounded random walk added to the reading: |drift| <= drift_max, and it never
 *          changes faster than drift_rate_per_s */
#ifndef BRIDLE_SENSOR_MODEL_H
#define BRIDLE_SENSOR_MODEL_H

#include <stdint.h>

#define SENSOR_RING 256u          /* history kept for the delay: 2.56 s at armsim's 10 ms updates */
#define SENSOR_DELAY_MAX_MS 2000u

typedef struct {
    /* settings */
    float sigma;                   /* noise standard deviation, reading units */
    uint32_t delay_ms;
    float drift_max;               /* reading units */
    float drift_rate_per_s;        /* reading units per second */
    int noise_on, delay_on, drift_on;
    /* state */
    uint32_t rng;
    float drift, drift_v;
    uint64_t last_ms;
    int started;
    uint64_t t[SENSOR_RING];
    float v[SENSOR_RING];
    uint32_t head, count;          /* head: next slot to write */
} sensor_model_t;

/* All effects off, the given settings stored for when they are switched on. */
void sensor_model_init(sensor_model_t *m, float sigma, uint32_t delay_ms, float drift_max,
                       float drift_rate_per_s, uint32_t seed);
/* One update: the true reading at now_ms in, the reading the gate is given out. With every
 * effect off it returns truth unchanged (and draws no random numbers). */
float sensor_model_apply(sensor_model_t *m, float truth, uint64_t now_ms);
/* Switch effects: -1 leaves one as it is. */
void sensor_model_set(sensor_model_t *m, int noise, int delay, int drift);
/* A standard normal draw from the model's own generator (exposed for the tests). */
float sensor_model_gauss(uint32_t *rng);

#endif /* BRIDLE_SENSOR_MODEL_H */
