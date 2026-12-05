/* rules.h: stable rule IDs and the short reasons sent as msg= in REJ lines.
 * Scene sentences for people live in web/src/gateSentences.ts, not here. */
#ifndef BRIDLE_RULES_H
#define BRIDLE_RULES_H

#define R_FMT_01 "R-FMT-01"
#define R_FMT_02 "R-FMT-02"
#define R_AUTH_01 "R-AUTH-01"
#define R_SEQ_01 "R-SEQ-01"
#define R_RATE_01 "R-RATE-01"
#define R_WDG_01 "R-WDG-01"
#define R_WDG_02 "R-WDG-02"
#define R_JL_00 "R-JL-00"
#define R_JL_01 "R-JL-01"
#define R_JL_02 "R-JL-02"
#define R_JL_03 "R-JL-03"
#define R_VEL_01 "R-VEL-01"
#define R_ZONE_01 "R-ZONE-01"
#define R_ZONE_02 "R-ZONE-02"
#define R_ZONE_03 "R-ZONE-03"
#define R_GRIP_01 "R-GRIP-01"
#define R_DL_01 "R-DL-01"
#define R_HEAT_01 "R-HEAT-01"
#define R_PROX_01 "R-PROX-01"
#define R_SNS_01 "R-SNS-01"
#define MSG_HEAT_01 "path enters the heat zone"
#define MSG_PROX_01 "too close to the user"
#define MSG_SNS_01 "a sensor cannot be trusted; cannot resume"
#define R_MON_01 "R-MON-01" /* S2: armwatch braked the motor; armgate goes FAULT */

#define MSG_FMT_01 "command not understood"
#define MSG_FMT_02 "value is not a real number in range"
#define MSG_AUTH_01 "only the operator can do that"
#define MSG_SEQ_01 "stale or repeated command"
#define MSG_RATE_01 "commands are coming too fast"
#define MSG_WDG_02 "arm is holding; operator must resume"
#define MSG_WDG_02_FAULT "motor fault; resume not allowed"
#define MSG_WDG_02_FAULT_MOVE "motor fault; nothing will move"
#define MSG_WDG_01 "lost contact with planner; holding"
#define MSG_WDG_01_RESUME "no heartbeat from the planner; cannot resume"
#define MSG_ZONE_01 "path enters the space around the user's head"
#define MSG_ZONE_02 "too fast near the user"
#define MSG_ZONE_03 "path would hit the table"
#define MSG_GRIP_HIGH "grip too strong for a cup"
#define MSG_GRIP_LOW "grip force below zero"
/* Plan dry-run (D-72): refusals of the PLAN line itself, under R-FMT-01. */
#define MSG_PLAN_STEP "a plan step must be MOVE or GRIP"
#define MSG_PLAN_STEPS "plan has too many steps"
/* R-JL-0n and R-VEL-01 build their msg from these parts. */
#define MSG_JL_BELOW "below its limit"
#define MSG_JL_ABOVE "above its limit"

#endif /* BRIDLE_RULES_H */
