/* median3.c: see median3.h. */
#include "median3.h"

#include <math.h>

float median3_of(float a, float b, float c)
{
    if (a > b) {
        float t = a;
        a = b;
        b = t;
    }
    if (b > c) {
        b = c;
    }
    return a > b ? a : b;
}

float median3_push(median3_t *m, float v, uint32_t seq)
{
    if (m->n == 0u || seq != m->seq) {
        m->h[0] = m->h[1];
        m->h[1] = m->h[2];
        m->h[2] = v;
        if (m->n < 3u) {
            m->n++;
        }
        m->seq = seq;
    }
    if (m->n < 3u || !isfinite(m->h[0]) || !isfinite(m->h[1]) || !isfinite(m->h[2])) {
        return m->h[2];
    }
    return median3_of(m->h[0], m->h[1], m->h[2]);
}
