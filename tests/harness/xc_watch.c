/* xc_watch.c: armwatch's side of the cross-check. Includes check.h only, never validate.h or fk.h. */
#include <stdlib.h>
#include <string.h>

#include "check.h"
#include "xc.h"

struct xc_watch {
    sample_t old;
    double old_t;
    int have_old;
};

double xc_watch_tipz(const float j[4]) { return tip_z(j); }
xc_watch_t *xc_watch_new(void) { return calloc(1, sizeof(xc_watch_t)); }
void xc_watch_free(xc_watch_t *w) { free(w); }
void xc_watch_reset(xc_watch_t *w) { memset(w, 0, sizeof(*w)); }

int xc_watch_sample(xc_watch_t *w, const float pos[4], double t_s, int *kind, char *what, unsigned size)
{
    sample_t s;
    memset(&s, 0, sizeof(s));
    memcpy(s.pos, pos, 4 * sizeof(float));
    int k = breach(&s, w->have_old ? &w->old : NULL, t_s - w->old_t, what, size);
    if (k >= 0) {
        *kind = strncmp(what, "gripper", 7) == 0 ? 2 : (strstr(what, "moving") != NULL ? 1 : 0);
        return k;
    }
    /* the same bookkeeping as armwatch's loop in main.c */
    if (!w->have_old || t_s - w->old_t >= SPEED_MIN_DT_S) {
        w->old = s;
        w->old_t = t_s;
        w->have_old = 1;
    }
    return -1;
}
