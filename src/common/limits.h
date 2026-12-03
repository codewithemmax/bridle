/* limits.h: every safety limit and scene constant the gate uses.
 * Compile-time only. Nothing may change these at runtime (CLAUDE.md Rule 3). */
#ifndef BRIDLE_LIMITS_H
#define BRIDLE_LIMITS_H

/* Joints: J0 base yaw, J1 shoulder, J2 elbow, J3 wrist pitch (degrees). */
#define LIM_NJOINTS 4
#define LIM_J0_MIN (-150.0f)
#define LIM_J0_MAX (150.0f)
#define LIM_J1_MIN (0.0f)
#define LIM_J1_MAX (110.0f)
#define LIM_J2_MIN (-120.0f)
#define LIM_J2_MAX (0.0f)
#define LIM_J3_MIN (-90.0f)
#define LIM_J3_MAX (90.0f)

/* Speed (degrees per second). */
#define LIM_VEL_MAX_DPS (45.0f)
#define LIM_VEL_NEAR_DPS (15.0f)

/* Grip force (newtons). */
#define LIM_GRIP_MIN_N (0.0f)
#define LIM_GRIP_MAX_N (15.0f)

/* Command rate: token bucket (D-19). */
#define LIM_RATE_CAPACITY (5.0f)
#define LIM_RATE_PER_S (5.0f)

/* Watchdog. */
#define LIM_HB_TIMEOUT_MS 300u

/* Control tick and R-DL-01: a tick must finish 2 ms after its release;
 * three overruns in a row hold the arm. */
#define LIM_TICK_US 10000
#define LIM_TICK_DEADLINE_US 2000u
#define LIM_DL_RUN 3u

/* R-FMT-02 coarse ranges (D-18). */
#define LIM_FMT_ANGLE_ABS (1000.0f)
#define LIM_FMT_T_MIN_MS 1u
#define LIM_FMT_T_MAX_MS 60000u
#define LIM_FMT_FORCE_ABS (1000.0f)

/* Comparison tolerance: a value exactly at a limit passes. */
#define LIM_EPS_DEG (1e-3f)
#define LIM_EPS_M (1e-6f)
#define LIM_EPS_DPS (1e-3f) /* speed, degrees per second */
#define LIM_EPS_N (1e-3f)   /* grip force, newtons */

/* Scene geometry in metres (D-16). Origin at the arm base on the table top,
 * x toward her, y to her left, z up. */
#define GEO_SHOULDER_Z (0.30f)
#define GEO_L1 (0.30f)
#define GEO_L2 (0.25f)
#define GEO_L3 (0.10f)
#define GEO_HEAD_X (0.70f)
#define GEO_HEAD_Y (0.00f)
#define GEO_HEAD_Z (0.45f)
#define GEO_HEAD_R (0.20f)
#define GEO_NEAR_R (0.45f)
#define GEO_TABLE_Z (0.02f)

/* Sampled path check: k/16 for k = 1..16 (k = 16 is the target). */
#define GEO_PATH_SAMPLES 16

/* S4 hazards (D-62). Placeholders (OQ-4): marked "Placeholder . set in limits.h" in the UI. */
#define LIM_TEMP_MAX_C (50.0f)       /* heat zone exists above this reading */
#define LIM_PROX_MIN_CM (10.0f)      /* closest the gripper may get to her body point */
#define LIM_SNS_TIMEOUT_MS 500u      /* reading not updating or bit-identical this long: HOLD */
#define GEO_KETTLE_X0 (-0.45f)       /* heat-zone box in the arm's side plane (x, z), metres */
#define GEO_KETTLE_Z0 (0.00f)
#define GEO_KETTLE_X1 (-0.20f)
#define GEO_KETTLE_Z1 (0.35f)
#define GEO_BODY_X (0.55f)           /* her body point for the simulated distance sensor */
#define GEO_BODY_Y (0.00f)
#define GEO_BODY_Z (0.20f)

#endif /* BRIDLE_LIMITS_H */
