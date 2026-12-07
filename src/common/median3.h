/* median3.h: the median of the last three readings of one simulated sensor (U-25, D-78).
 * Pure: no I/O, no clock. armgate decides the heat zone (R-HEAT-01) and R-PROX-01 on this
 * value, so one noisy reading cannot switch the zone on or stop a move by itself (measured in
 * U-23: at a true 49.5 C the zone flapped 118 times a minute on single readings).
 * Cost: a real step shows one new reading late (10 ms at the gate's tick). R-SNS-01 still uses
 * the raw readings, so a frozen or stuck sensor is held exactly as before.
 * Until three readings have arrived, the newest reading is used as it is. A reading that is not a
 * finite number is passed through unfiltered (so the gate never hides it). */
#ifndef BRIDLE_MEDIAN3_H
#define BRIDLE_MEDIAN3_H

#include <stdint.h>

typedef struct {
    float h[3];       /* the last three readings, oldest first after the count fills */
    uint32_t n;       /* readings taken, capped at 3 */
    uint32_t seq;     /* the sensor counter of the newest reading */
} median3_t;

/* Take a reading if its counter is new; return the value to decide on. */
float median3_push(median3_t *m, float v, uint32_t seq);
/* The median of three numbers. */
float median3_of(float a, float b, float c);

#endif /* BRIDLE_MEDIAN3_H */
