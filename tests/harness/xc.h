/* xc.h: the three translation units of the cross-check talk through this header only, in plain
 * C types, so the gate's code (validate.c, fk.c) and armwatch's code (check.c) never meet in
 * one translation unit (U-22, context/4 C rule 11). Host-only test tool. */
#ifndef XC_H
#define XC_H

typedef struct xc_gate xc_gate_t;
typedef struct xc_watch xc_watch_t;

/* ---- the gate side (xc_gate.c: validate.c and fk.c) ---- */
xc_gate_t *xc_gate_new(const float j[4], int hot, unsigned long long ms);
void xc_gate_free(xc_gate_t *g);
void xc_gate_j(const xc_gate_t *g, float out[4]);
unsigned xc_gate_next_seq(const xc_gate_t *g);
/* Send one MOVE line at now_ms (a fresh heartbeat is assumed just before). 1 if accepted:
 * the state then takes the target as arrived. rule gets the refusal's rule ID (16 bytes). */
int xc_gate_move(xc_gate_t *g, const char *line, unsigned long long now_ms, char rule[16]);
void xc_gate_tip(const float j[4], float xyz[3]);
float xc_gate_head_dist(const float xyz[3]);

/* ---- armwatch's side (xc_watch.c: check.c only) ---- */
double xc_watch_tipz(const float j[4]);
xc_watch_t *xc_watch_new(void);
void xc_watch_free(xc_watch_t *w);
void xc_watch_reset(xc_watch_t *w);
/* One 10 ms sample at time t_s, as armwatch's loop does it. -1 no breach; else the joint index
 * (3 for the table plane). kind: 0 joint limit, 1 joint speed, 2 table plane. */
int xc_watch_sample(xc_watch_t *w, const float pos[4], double t_s, int *kind, char *what, unsigned size);

#endif
