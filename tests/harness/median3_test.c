/* median3_test.c: the gate's median-of-3 sensor filter (U-25, D-78). Host only. */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "median3.h"

static int bad;
#define CHECK(c, ...) do { printf((c) ? "ok   " : "FAIL "); printf(__VA_ARGS__); printf("\n"); if (!(c)) bad++; } while (0)

int main(void)
{
    float v[3] = {1, 2, 3};
    int perm_ok = 1;
    int p[6][3] = {{0, 1, 2}, {0, 2, 1}, {1, 0, 2}, {1, 2, 0}, {2, 0, 1}, {2, 1, 0}};
    for (int i = 0; i < 6; i++) perm_ok &= median3_of(v[p[i][0]], v[p[i][1]], v[p[i][2]]) == 2.0f;
    CHECK(perm_ok && median3_of(5, 5, 1) == 5.0f && median3_of(-1, 7, 7) == 7.0f, "median of three, every order and ties");

    median3_t m;
    memset(&m, 0, sizeof(m));
    CHECK(median3_push(&m, 49.6f, 1) == 49.6f && median3_push(&m, 49.7f, 2) == 49.7f, "before three readings: the newest as it is");
    CHECK(median3_push(&m, 49.5f, 3) == 49.6f, "three readings: their median");
    CHECK(median3_push(&m, 50.4f, 4) == 49.7f, "one reading over 50 among readings under it does not get through");
    CHECK(median3_push(&m, 49.6f, 5) == 49.6f, "and is gone at the next reading");
    CHECK(median3_push(&m, 60.0f, 5) == 49.6f, "the same counter again is not a new reading");

    /* a real step from 21 to 68 shows after two readings: one reading (10 ms) late */
    memset(&m, 0, sizeof(m));
    for (uint32_t s = 1; s <= 3; s++) (void)median3_push(&m, 21.0f, s);
    float a = median3_push(&m, 68.0f, 4), b = median3_push(&m, 68.0f, 5);
    CHECK(a == 21.0f && b == 68.0f, "a real step comes through one reading late (%.0f then %.0f)", (double)a, (double)b);

    /* a distance falling steadily (an approach) is followed with one reading of lag */
    memset(&m, 0, sizeof(m));
    int lag_ok = 1;
    for (uint32_t s = 1; s <= 50; s++) {
        float d = 30.0f - 0.5f * (float)s;
        float f = median3_push(&m, d, s);
        if (s >= 3 && f != 30.0f - 0.5f * (float)(s - 1)) lag_ok = 0;
    }
    CHECK(lag_ok, "a steady approach is followed exactly one reading behind");

    /* not a finite number: passed through, never hidden */
    memset(&m, 0, sizeof(m));
    (void)median3_push(&m, 10, 1);
    (void)median3_push(&m, 11, 2);
    CHECK(isnan(median3_push(&m, NAN, 3)), "a NaN reading is passed through, not filtered away");

    printf(bad ? "median3_test: %d FAILED\n" : "median3_test: all passed\n", bad);
    return bad ? 1 : 0;
}
