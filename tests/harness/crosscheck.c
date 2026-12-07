/* crosscheck.c: random moves judged by the gate (validate.c) and, separately, by armwatch's own
 * checks (check.c). Reports where they disagree (U-22, D-75). Host only, never built for QNX.
 *
 *   crosscheck [N] [seed] [--save DIR] [--quiet]     N scenarios (default 100000), seed (default 1)
 *
 * The gate and armwatch sides are separate translation units (xc_gate.c, xc_watch.c); this file
 * sees neither validate.h nor check.h. Simulation only: an accepted move is executed the way
 * armgate's step_motion() does it (linear in time, each joint capped at LIM_VEL_MAX_DPS per 10 ms
 * tick) and every tick's joints go to armwatch's breach() as armwatch's loop would feed them.
 * Limits of this test: the arm follows the setpoints exactly (no motor lag), a move starts only
 * after the last one arrived, and sample times are exact multiples of 10 ms (armwatch's real
 * samples jitter and start 5 ms off the gate's phase). */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "limits.h"
#include "xc.h"

#define DEG_TO_RAD (3.14159265358979 / 180.0)
#define MAX_TICKS 40000
#define MAX_RULES 48

static const float LO[4] = {LIM_J0_MIN, LIM_J1_MIN, LIM_J2_MIN, LIM_J3_MIN};
static const float HI[4] = {LIM_J0_MAX, LIM_J1_MAX, LIM_J2_MAX, LIM_J3_MAX};

/* ---- random numbers: splitmix64, so a seed gives the same run everywhere ---- */
static uint64_t g_rng;
static uint64_t next64(void)
{
    uint64_t z = (g_rng += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}
static double u01(void) { return (double)(next64() >> 11) / 9007199254740992.0; }
static double uni(double a, double b) { return a + (b - a) * u01(); }
static int pick(int n) { return (int)(next64() % (uint64_t)n); }
static double logu(double a, double b) { return exp(uni(log(a), log(b))); }

/* ---- the scenario generator ---- */
static void rand_in_limits(float j[4])
{
    for (int k = 0; k < 4; k++) j[k] = (float)uni(LO[k], HI[k]);
}

static int above_table(const float j[4], double margin) { return xc_watch_tipz(j) >= GEO_TABLE_Z + margin; }

static void near_table(float j[4]);
static void path_z_n(const float from[4], const float to[4], int n, double *z16, double *zdense);
static void start_pose(float j[4])
{
    for (int tries = 0; tries < 1000; tries++) {
        rand_in_limits(j);
        if (pick(10) < 3) near_table(j);
        if (above_table(j, 0.02)) return;
    }
    j[0] = 0; j[1] = 60; j[2] = -100; j[3] = -20;
}

/* just inside or just outside a limit, one joint at a time */
static void near_limits(float j[4])
{
    rand_in_limits(j);
    int n = 1 + pick(3);
    for (int i = 0; i < n; i++) {
        int k = pick(4);
        int hi = pick(2);
        double off = pick(2) ? uni(0.0, 0.6) : uni(0.0, 3.0) * (pick(4) == 0 ? 1.0 : 0.01);
        int outside = pick(2);
        double edge = hi ? HI[k] : LO[k];
        j[k] = (float)(edge + (hi ? 1 : -1) * (outside ? off : -off));
    }
}

static void far_outside(float j[4])
{
    rand_in_limits(j);
    int k = pick(4);
    double mag = pick(3) == 0 ? uni(1.0, 900.0) : uni(10.0, 200.0);
    j[k] = (float)(pick(2) ? HI[k] + mag : LO[k] - mag);
}

/* a target whose tip ends within +-3 cm of the table plane, found by scanning joint 3 */
static void near_table(float j[4])
{
    rand_in_limits(j);
    double want = GEO_TABLE_Z + uni(-0.03, 0.03);
    double best = 1e9;
    float bj3 = j[3];
    for (float a = LO[3]; a <= HI[3]; a += 0.5f) {
        j[3] = a;
        double d = fabs(xc_watch_tipz(j) - want);
        if (d < best) { best = d; bj3 = a; }
    }
    j[3] = bj3;
}

/* a target within 5 to 50 cm of her head: inside the head sphere, the near-you zone or just past it */
static void near_head(float j[4])
{
    for (int tries = 0; tries < 400; tries++) {
        rand_in_limits(j);
        float p[3];
        xc_gate_tip(j, p);
        float d = xc_gate_head_dist(p);
        if (d > 0.05f && d < 0.50f) return;
    }
}

/* hunt for a target whose straight line dips furthest under the table plane between the gate's
 * 16 sample points while every one of those points stays above it (so the gate accepts it) */
static void dip_hunt(const float from[4], float t[4])
{
    double best = -1e9;
    float bj[4];
    memcpy(bj, from, sizeof(bj));
    for (int c = 0; c < 80; c++) {
        float cand[4];
        rand_in_limits(cand);
        if (pick(2)) near_table(cand);
        double z16, zd;
        path_z_n(from, cand, 320, &z16, &zd);
        if (z16 < GEO_TABLE_Z + 0.0005) continue;           /* the gate would refuse this one */
        if (z16 - zd > best) { best = z16 - zd; memcpy(bj, cand, sizeof(bj)); }
    }
    memcpy(t, bj, sizeof(bj));
}

static double max_delta(const float a[4], const float b[4])
{
    double m = 0;
    for (int k = 0; k < 4; k++) m = fmax(m, fabs((double)b[k] - (double)a[k]));
    return m;
}

static unsigned pick_duration(const float from[4], const float to[4])
{
    double d = max_delta(from, to);
    double ms;
    switch (pick(10)) {
    case 0: case 1: case 2: case 3: ms = d / uni(5.0, 44.0) * 1000.0; break;     /* a plausible speed */
    case 4: case 5: ms = d / uni(43.0, 47.0) * 1000.0; break;                    /* right at the limit */
    case 6: ms = uni(1.0, 20.0); break;                                          /* tiny */
    case 7: ms = uni(30000.0, 60000.0); break;                                   /* huge */
    default: ms = logu(1.0, 60000.0); break;
    }
    if (ms < 1.0) ms = 1.0;
    if (ms > 60000.0) ms = 60000.0;
    return (unsigned)ms;
}

/* ---- executing a move the way armgate does, and feeding armwatch ---- */
typedef struct {
    int tick;            /* breach at this 10 ms sample, or -1 */
    int joint, kind;
    char what[96];
    float at[4];         /* joints at the breach */
    int ticks;           /* samples until the move arrived */
    double zmin_exec;    /* lowest tip height of the executed path */
} sim_t;

static void simulate(xc_watch_t *w, const float from[4], const float to[4], unsigned T_ms, sim_t *out)
{
    float j[4];
    memcpy(j, from, sizeof(j));
    xc_watch_reset(w);
    memset(out, 0, sizeof(*out));
    out->tick = -1;
    out->zmin_exec = xc_watch_tipz(j);
    int kind = 0;
    int r = xc_watch_sample(w, j, 0.0, &kind, out->what, sizeof(out->what));
    if (r >= 0) { out->tick = 0; out->joint = r; out->kind = kind; memcpy(out->at, j, sizeof(j)); }
    float step = LIM_VEL_MAX_DPS * 0.01f;
    for (int k = 1; k <= MAX_TICKS; k++) {
        float s = (float)(k * 10) / (float)T_ms;
        if (s > 1.0f) s = 1.0f;
        int arrived = 1;
        for (int i = 0; i < 4; i++) {
            float want = from[i] + (to[i] - from[i]) * s;
            float d = want - j[i];
            if (d > step) d = step; else if (d < -step) d = -step;
            j[i] += d;
            if (fabsf(to[i] - j[i]) > LIM_EPS_DEG) arrived = 0;
        }
        if (arrived) memcpy(j, to, sizeof(j));
        double z = xc_watch_tipz(j);
        if (z < out->zmin_exec) out->zmin_exec = z;
        if (out->tick < 0) {
            r = xc_watch_sample(w, j, k * 0.01, &kind, out->what, sizeof(out->what));
            if (r >= 0) { out->tick = k; out->joint = r; out->kind = kind; memcpy(out->at, j, sizeof(j)); }
        }
        out->ticks = k;
        if (arrived) break;
    }
}

/* lowest tip height on the straight joint-space line: at the gate's 16 sample points, and densely */
static void path_z_n(const float from[4], const float to[4], int n, double *z16, double *zdense)
{
    *z16 = 1e9;
    *zdense = 1e9;
    for (int k = 0; k <= n; k++) {
        float s = (float)k / (float)n, j[4], p[3];
        for (int i = 0; i < 4; i++) j[i] = from[i] + (to[i] - from[i]) * s;
        xc_gate_tip(j, p);
        if (p[2] < *zdense) *zdense = p[2];
        if (k % (n / GEO_PATH_SAMPLES) == 0 && k > 0 && p[2] < *z16) *z16 = p[2];
    }
}

static void path_z(const float from[4], const float to[4], double *z16, double *zdense)
{
    path_z_n(from, to, 2000, z16, zdense);
}

/* ---- counting ---- */
typedef struct { char rule[16]; long n; } rule_count_t;
static rule_count_t g_refused_ok[MAX_RULES];     /* refused by the gate, armwatch alone would allow */
static rule_count_t g_refused_both[MAX_RULES];   /* refused by the gate, armwatch would stop it too */
static int g_n_ok, g_n_both;

static void bump(rule_count_t *tab, int *n, const char *rule)
{
    for (int i = 0; i < *n; i++) if (strcmp(tab[i].rule, rule) == 0) { tab[i].n++; return; }
    if (*n < MAX_RULES) { snprintf(tab[*n].rule, sizeof(tab[*n].rule), "%s", rule); tab[*n].n = 1; (*n)++; }
}

static int cmp_rule(const void *a, const void *b)
{
    return strcmp(((const rule_count_t *)a)->rule, ((const rule_count_t *)b)->rule);
}

int main(int argc, char **argv)
{
    long N = 100000;
    unsigned long long seed = 1;
    const char *save = NULL;
    int quiet = 0, pos = 0;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--save") == 0 && i + 1 < argc) save = argv[++i];
        else if (strcmp(argv[i], "--quiet") == 0) quiet = 1;
        else if (pos == 0) { N = atol(argv[i]); pos++; }
        else if (pos == 1) { seed = strtoull(argv[i], NULL, 10); pos++; }
    }
    g_rng = seed * 0x2545F4914F6CDD1Dull + 12345u;

    xc_watch_t *w = xc_watch_new();
    long moves = 0, accepted = 0, refused = 0, c3_accept = 0, c1 = 0, c1_kind[3] = {0, 0, 0};
    long c1_reason[4] = {0, 0, 0, 0};
    long dips = 0, near_table_acc = 0;   /* accepted moves whose straight line dips under the table plane / ends within 3 cm of it */
    double deepest_dip = 0.0;
    long lagged = 0;      /* accepted moves that arrived later than asked because of the speed cap */
    long hot_scen = 0;
    long kinds[7] = {0, 0, 0, 0, 0, 0, 0};

    for (long sc = 0; sc < N; sc++) {
        float j[4];
        start_pose(j);
        int hot = pick(5) == 0;
        hot_scen += hot;
        unsigned long long now = 10000;
        xc_gate_t *g = xc_gate_new(j, hot, now);
        int chain = 1 + pick(6);
        for (int m = 0; m < chain; m++) {
            float from[4], t[4];
            xc_gate_j(g, from);
            int kind;
            int r = pick(100);
            if (r < 22) { kind = 0; rand_in_limits(t); }
            else if (r < 40) { kind = 1; near_limits(t); }
            else if (r < 45) { kind = 2; far_outside(t); }
            else if (r < 60) { kind = 3; near_table(t); }
            else if (r < 78) { kind = 4; near_head(t); }
            else if (r < 90) { kind = 6; dip_hunt(from, t); }
            else { kind = 5; rand_in_limits(t); }
            kinds[kind]++;
            unsigned T = pick_duration(from, t);
            char line[160];
            snprintf(line, sizeof(line), "MOVE seq=%u j=%.4f,%.4f,%.4f,%.4f t=%u", xc_gate_next_seq(g) + 1u,
                     (double)t[0], (double)t[1], (double)t[2], (double)t[3], T);
            float tp[4];     /* the target as the gate reads the line */
            if (sscanf(strstr(line, "j="), "j=%f,%f,%f,%f", &tp[0], &tp[1], &tp[2], &tp[3]) != 4) continue;

            now += 100;
            char rule[16];
            int ok = xc_gate_move(g, line, now, rule);
            sim_t sim;
            simulate(w, from, tp, T, &sim);
            moves++;
            int breached = sim.tick >= 0;
            if (ok) {
                accepted++;
                if (sim.ticks * 10 > (int)T + 20) lagged++;
                {
                    double z16a, zda;
                    path_z(from, tp, &z16a, &zda);
                    if (zda < GEO_TABLE_Z - LIM_EPS_M) {
                        dips++;
                        if (GEO_TABLE_Z - zda > deepest_dip) deepest_dip = GEO_TABLE_Z - zda;
                    }
                    if (zda < GEO_TABLE_Z + 0.03) near_table_acc++;
                }
                if (!breached) {
                    c3_accept++;
                } else {
                    c1++;
                    c1_kind[sim.kind]++;
                    double z16, zd;
                    path_z(from, tp, &z16, &zd);
                    const char *why;
                    int rc;
                    if (sim.kind == 2) {
                        float p[3];
                        xc_gate_tip(sim.at, p);
                        if (fabs(p[2] - xc_watch_tipz(sim.at)) > 1e-3) { why = "the two forward-kinematics formulations differ here"; rc = 3; }
                        else if (zd < GEO_TABLE_Z - 0.01 && z16 >= GEO_TABLE_Z - LIM_EPS_M) { why = "sampled path check: the dip falls between the gate's 16 sample points"; rc = 0; }
                        else if (zd >= GEO_TABLE_Z - 0.01) { why = "the executed path differs from the straight line (the 45 deg/s cap makes joints lag)"; rc = 1; }
                        else { why = "other table case, see the numbers"; rc = 2; }
                    } else if (sim.kind == 0) { why = "joint limit: the gate accepted a target armwatch's margin does not allow"; rc = 2; }
                    else { why = "joint speed"; rc = 2; }
                    c1_reason[rc]++;
                    if (!quiet) {
                        printf("FINDING %ld: scenario %ld move %d, gate ACCEPTED, armwatch would BRAKE: %s (sample %d, %.2f s)\n", c1, sc, m + 1, sim.what, sim.tick, sim.tick * 0.01);
                        printf("  would have caught it: %s; %s\n", sim.kind == 2 ? "R-ZONE-03 (table plane)" : sim.kind == 0 ? "R-JL-01 (joint limit)" : "R-VEL-01 (joint speed)", why);
                        printf("  lowest tip z: gate's 16 samples %.4f m, dense straight line %.4f m, executed %.4f m (table %.2f m, armwatch margin %.2f m)\n", z16, zd, sim.zmin_exec, (double)GEO_TABLE_Z, 0.01);
                    }
                    if (save) {
                        char path[512];
                        snprintf(path, sizeof(path), "%s/crosscheck-%ld.txt", save, c1);
                        FILE *f = fopen(path, "w");
                        if (f) {
                            fprintf(f, "# crosscheck finding %ld: the gate ACCEPTED this move and armwatch's check would BRAKE\n", c1);
                            fprintf(f, "# found by: build/host/crosscheck %ld %llu   (scenario %ld, move %d of %d)\n", N, seed, sc, m + 1, chain);
                            fprintf(f, "# armwatch: %s (sample %d, %.2f s into the move)\n", sim.what, sim.tick, sim.tick * 0.01);
                            fprintf(f, "# why: %s\n", why);
                            fprintf(f, "# lowest tip z: gate's 16 samples %.4f m, dense straight line %.4f m, executed %.4f m; table plane %.2f m\n", z16, zd, sim.zmin_exec, (double)GEO_TABLE_Z);
                            fprintf(f, "# Gate side, with tests/harness/vcheck (build/host/vcheck < this file): expect OK.\n");
                            fprintf(f, "@state j=%.9g,%.9g,%.9g,%.9g g=0 seq=%u tokens=5 ms=%llu hb=%llu mode=ARMED%s\n",
                                    (double)from[0], (double)from[1], (double)from[2], (double)from[3], xc_gate_next_seq(g) - 1u,
                                    now - 100, now, hot ? " zone=kettle temp=60" : "");
                            fprintf(f, "@now %llu\n%s\n", now, line);
                            fclose(f);
                        }
                    }
                }
            } else {
                refused++;
                bump(breached ? g_refused_both : g_refused_ok, breached ? &g_n_both : &g_n_ok, rule);
            }
        }
        xc_gate_free(g);
    }
    xc_watch_free(w);

    qsort(g_refused_ok, (size_t)g_n_ok, sizeof(rule_count_t), cmp_rule);
    qsort(g_refused_both, (size_t)g_n_both, sizeof(rule_count_t), cmp_rule);
    printf("crosscheck: seed %llu, %ld scenarios (%ld with a hot kettle), %ld moves judged by the gate and simulated for armwatch\n", seed, N, hot_scen, moves);
    printf("  generator mix (moves): uniform %ld, near limits %ld, far outside %ld, ending near the table %ld, near her head %ld, uniform again %ld, hunting for a table dip %ld\n",
           kinds[0], kinds[1], kinds[2], kinds[3], kinds[4], kinds[5], kinds[6]);
    printf("  gate accepted %ld, refused %ld; accepted moves that took longer than asked (speed cap) %ld\n", accepted, refused, lagged);
    printf("1. gate ACCEPTED and armwatch BREACHED: %ld (joint limit %ld, joint speed %ld, table plane %ld)\n", c1, c1_kind[0], c1_kind[1], c1_kind[2]);
    if (c1) printf("     table: between the gate's 16 samples %ld, executed path off the straight line %ld, formulations differ %ld, other %ld\n",
                   c1_reason[0], c1_reason[1], c1_reason[3], c1_reason[2]);
    printf("   table plane, accepted moves: %ld pass within 3 cm of it; %ld have a straight line that dips under it between the gate's 16 sample points (deepest %.1f mm; armwatch's margin is 10 mm)\n",
           near_table_acc, dips, deepest_dip * 1000.0);
    long n2 = 0, n3b = 0;
    for (int i = 0; i < g_n_ok; i++) n2 += g_refused_ok[i].n;
    for (int i = 0; i < g_n_both; i++) n3b += g_refused_both[i].n;
    printf("2. gate REFUSED, armwatch alone would have allowed: %ld (the gate is stricter on purpose)\n", n2);
    for (int i = 0; i < g_n_ok; i++) printf("     %-9s %ld\n", g_refused_ok[i].rule, g_refused_ok[i].n);
    printf("3. both agree: %ld (both accept %ld, both would stop %ld)\n", c3_accept + n3b, c3_accept, n3b);
    for (int i = 0; i < g_n_both; i++) printf("     both stop, gate rule %-9s %ld\n", g_refused_both[i].rule, g_refused_both[i].n);
    return c1 ? 3 : 0;
}
