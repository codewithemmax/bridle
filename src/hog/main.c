/* hog: operator tooling for scripts/trace.sh only (T-5.3). Spins one CPU for a set
 * number of seconds, then exits by itself. It times itself because at priority 62 it
 * starves any shell that could stop it. Never part of the arm. Run as:
 *   on -p 62 ./hog 20 */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static double now_s(void)
{
    struct timespec ts;
    (void)clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

int main(int argc, char **argv)
{
    double secs = (argc > 1) ? atof(argv[1]) : 20.0;
    if (secs <= 0.0 || secs > 60.0) {
        fprintf(stderr, "hog: seconds must be in (0, 60]\n");
        return 2;
    }
    const double end = now_s() + secs;
    volatile unsigned long spins = 0;
    while (now_s() < end) {
        spins++;
    }
    return 0;
}
