/* sensor_model_test.c: gcc tests for src/armsim/sensor_model.c (U-23, D-77). Host only. */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "sensor_model.h"

static int bad;
#define CHECK(cond, ...) do { if (cond) { printf("ok   "); } else { printf("FAIL "); bad++; } printf(__VA_ARGS__); printf("\n"); } while (0)

int main(void)
{
    sensor_model_t m;

    /* IDEAL is bit-identical: every input comes back unchanged, and no random number is drawn */
    sensor_model_init(&m, 0.3f, 100, 0.5f, 0.5f / 60.0f, 7u);
    uint32_t rng0 = m.rng;
    int same = 1;
    float vals[] = {21.0f, 21.0123f, -0.0f, 49.999996f, 50.000004f, 1e-30f, 1234.5f};
    for (int i = 0; i < 100000; i++) {
        float x = vals[i % 7] + (float)(i % 97) * 0.0137f;
        float y = sensor_model_apply(&m, x, (uint64_t)i * 10u);
        if (memcmp(&x, &y, sizeof(x)) != 0) {
            same = 0;
        }
    }
    CHECK(same && m.rng == rng0, "ideal: 100000 readings returned bit for bit, generator untouched");

    /* noise: mean about 0, standard deviation about sigma, roughly Gaussian tails */
    sensor_model_init(&m, 0.3f, 100, 0.5f, 0.5f / 60.0f, 11u);
    sensor_model_set(&m, 1, 0, 0);
    double s = 0, s2 = 0;
    long in1 = 0, in2 = 0, over4 = 0;
    const long N = 200000;
    for (long i = 0; i < N; i++) {
        double e = (double)sensor_model_apply(&m, 50.0f, (uint64_t)i * 10u) - 50.0;
        s += e;
        s2 += e * e;
        in1 += fabs(e) <= 0.3;
        in2 += fabs(e) <= 0.6;
        over4 += fabs(e) > 1.2;
    }
    double mean = s / N, sd = sqrt(s2 / N - mean * mean);
    CHECK(fabs(mean) < 0.005, "noise mean %.4f (want about 0)", mean);
    CHECK(fabs(sd - 0.3) < 0.006, "noise sd %.4f (want 0.300)", sd);
    CHECK(fabs((double)in1 / N - 0.6827) < 0.01 && fabs((double)in2 / N - 0.9545) < 0.01,
          "within 1 and 2 sigma: %.3f and %.3f (Gaussian 0.683, 0.954)", (double)in1 / N, (double)in2 / N);
    CHECK(over4 < N / 5000, "beyond 4 sigma: %ld of %ld (a sum of 12 uniforms is bounded at 6 sigma)", over4, N);

    /* delay: with readings every 1 ms, the output is exactly the input of N ms ago */
    for (unsigned d = 0; d <= 250; d += 50) {
        sensor_model_init(&m, 0.3f, d, 0.5f, 0.5f / 60.0f, 3u);
        sensor_model_set(&m, 0, 1, 0);
        int exact = 1;
        for (uint64_t t = 0; t < 2000; t++) {
            float y = sensor_model_apply(&m, (float)t, t);
            if (t >= d && y != (float)(t - d)) {
                exact = 0;
            }
            if (t < d && y != 0.0f) {
                exact = 0;      /* before N ms of history: the oldest reading kept */
            }
        }
        CHECK(exact, "delay %u ms: every output is the reading of exactly %u ms before", d, d);
    }
    /* at armsim's 10 ms updates, 100 ms delay gives the reading 100 ms old */
    sensor_model_init(&m, 0.3f, 100, 0.5f, 0.5f / 60.0f, 3u);
    sensor_model_set(&m, 0, 1, 0);
    float y = 0;
    for (uint64_t t = 0; t <= 1000; t += 10) {
        y = sensor_model_apply(&m, (float)t, t);
    }
    CHECK(y == 900.0f, "delay 100 ms at 10 ms updates: at t=1000 the gate sees the t=900 reading (%.0f)", (double)y);

    /* drift: bounded, and never faster than the rate */
    sensor_model_init(&m, 0.3f, 100, 0.5f, 0.5f / 60.0f, 5u);
    sensor_model_set(&m, 0, 0, 1);
    double maxabs = 0, worst_rate = 0, prev = 0, minute_ago[6001];
    int reached = 0;
    for (long i = 0; i < 3600L * 100L; i++) {      /* one hour at 10 ms */
        double d = (double)sensor_model_apply(&m, 0.0f, (uint64_t)i * 10u);
        maxabs = fmax(maxabs, fabs(d));
        if (i > 0) {
            worst_rate = fmax(worst_rate, fabs(d - prev) / 0.01);
        }
        prev = d;
        if (i >= 6000 && fabs(d - minute_ago[i % 6000]) > 0.5 + 1e-4) {
            reached = 1;
        }
        minute_ago[i % 6000] = d;
    }
    CHECK(maxabs <= 0.5 + 1e-6, "drift stays within +-0.5 over one hour (max %.3f)", maxabs);
    CHECK(worst_rate <= 0.5 / 60.0 + 1e-6, "drift never faster than 0.5 per minute (worst %.4f per s)", worst_rate);
    CHECK(!reached, "no minute changes the drift by more than 0.5");
    CHECK(maxabs > 0.05, "drift does move (max %.3f)", maxabs);

    /* drift off resets it; a long gap does not make a long drift */
    sensor_model_set(&m, -1, -1, 0);
    CHECK(sensor_model_apply(&m, 1.0f, 99999999u) == 1.0f, "drift off: the reading is exact again");

    /* switching every effect off returns to ideal at once */
    sensor_model_init(&m, 0.3f, 100, 0.5f, 0.5f / 60.0f, 9u);
    sensor_model_set(&m, 1, 1, 1);
    for (uint64_t t = 0; t < 1000; t += 10) {
        (void)sensor_model_apply(&m, 21.0f, t);
    }
    sensor_model_set(&m, 0, 0, 0);
    CHECK(sensor_model_apply(&m, 21.5f, 1010) == 21.5f, "all off again: the reading is exact at once");

    printf(bad ? "sensor_model_test: %d FAILED\n" : "sensor_model_test: all passed\n", bad);
    return bad ? 1 : 0;
}
