# Bridle work units (units.md)

Document owner: Olayinka Emmanuel
Depends on: context/4, context/5, context/6
Purpose: Split the WBS into units Claude Code can take one at a time, each with owned files, inputs, a done test and the gates to run. Start every unit with the Q&A check (context/5 section 2).

---

## 1. Dependency graph

```text
[U-01 Repo setup]
      |
      v
[U-02 validate.c + tests] ---> [U-11 Fuzz + replay (S1)]
      |
      v
[U-03 armgate resmgr + tick + watchdog] ---> [U-04 armsim]
      |                                          |
      |                                          +--> [U-12 armwatch (S2)]
      |                                          +--> [U-14 Hazards (S4)]  (after M2)
      v
[U-05 paneld + aiproxy + users/sandbox] ---> [U-13 Supervisor (S3)]   [U-15 Event telemetry (C1), last]
      |
      v
[U-06 Host bridge + mock planner] ---> [U-07 Claude planner + IK]
      |
      v
[U-08 Web shell + scene + rein] ---> [U-09 Console complete] ---> [U-10 Red Team, Timing, Connect]
                                                                        |
                                                                        v
                                                               [U-16 Submission]
```

Lanes once U-03 works: C lane (U-04, U-05, U-12), host lane (U-06, U-07), web lane (U-08, U-09). Solo, so lanes are an order of preference, not parallel people.

## 2. Units

### U-01 Repo setup
- Tasks: T-0.8, T-0.9, T-0.10, T-0.11
- Files: README.md (skeleton), LICENSE, .gitignore, .env.example, scripts/*.sh, docs/*
- Inputs: context/4 sections 1 to 3
- Done when: `scripts/build.sh` and `scripts/test.sh` run (even with no sources yet), `scripts/run.sh` boots the VM, docs/design.md exists, day checks recorded in the tracker
- Gates: G11

### U-02 validate.c and rule tests
- Tasks: T-1.1 to T-1.6, attacks.yaml skeleton
- Files: src/common/*, tests/harness/vcheck.c, tests/test_rules.py, tests/test_fk.py, tests/attacks.yaml
- Inputs: context/2 section 5, context/4 sections 4 and 7
- Done when: every rule has pass, fail and boundary tests; every attacks.yaml case with as_sent gives its expected verdict; gcc build has zero warnings
- Gates: G1, G2

### U-03 armgate
- Tasks: T-1.7, T-1.8, T-1.9, T-1.11
- Files: src/armgate/*
- Inputs: context/2 sections 2, 4, 7, 8; QNX resource manager example
- Done when (live): `ls -l /dev/arm` shows cmd, state, admin with the right modes; a valid MOVE returns OK and the joints in `cat /dev/arm/state` move toward the target at the speed limit; a bad line returns REJ with the right rule; no heartbeat means HOLD; RESUME on admin clears it; pidin shows the tick thread at 70
- Gates: G1 to G4
- Fallback: if /dev/arm is not working by Wed 2 Dec 23:59, switch to name_attach and MsgSend (proven in ~/mp) and record the decision

### U-04 armsim
- Tasks: T-1.10
- Files: src/armsim/main.c, motor.c
- Done when (live): only the gate's user can open /dev/motor; slay armgate makes the motor brake within 30 ms (log line); /dev/motor/state readable
- Gates: G3, G4

### U-05 QNX services and sandbox
- Tasks: T-2.1 to T-2.5
- Files: src/aiproxy/*, src/paneld/*, scripts/deploy.sh (user start-up)
- Done when (live): Python sends a MOVE to 7001 and gets the reply; 7002 streams state at about 30 Hz; ESTOP and RESUME through paneld work; as user planner, open /dev/motor, write /dev/arm/admin and slay armgate are all refused; each process runs as its own user
- Gates: G3, G4

### U-06 Host bridge and mock planner
- Tasks: T-3.1 to T-3.4, T-3.8
- Files: host/bridle_host/app.py, config.py, bridge/*, planner/mock.py
- Done when: with PLANNER=mock, a quick action moves the arm end to end; heartbeat keeps the gate ARMED and stopping the host app causes HOLD within 300 ms; WebSocket emits state, decision, chat, boot
- Gates: G6, G4

### U-07 Claude planner and IK
- Tasks: T-3.5, T-3.6, T-3.7
- Files: host/bridle_host/planner/claude.py, tools.py, prompts.py, ik.py, replan.py, bridge/attacks.py
- Inputs: context/2 section 9; OQ-7 answered
- Done when: "Bring me my cup" works with PLANNER=claude; T02 shows a refusal then a slower accepted replan; after 3 refusals Claude asks the person; J02 reaches the gate and is refused with R-ZONE-01
- Gates: G6, G5 (subset)

### U-08 Web shell, scene and rein
- Tasks: T-4.1 to T-4.5
- Files: web/* (shell/, console/Scene.ts, motif/rein.ts, store.ts, ws.ts, tokens.css)
- Inputs: context/3 sections 2, 3, 5, 7; boards in docs/design/boards; OQ-8 answered
- Done when: the arm moves only from state frames; the rein draws asked and done from real data; Stop works with Esc and sends ESTOP; Not live after 1 s with the arm dashed; matches the Console board at 1920×1080
- Gates: G7, G8

### U-09 Console complete
- Tasks: T-4.6 to T-4.10
- Files: web/src/console/Decisions.ts, Gate.ts, Conversation.ts, copy/gateSentences.ts, shell/PermissiveBand.ts
- Inputs: context/3 sections 4, 6, 8; OQ-2 answered
- Done when: every console state matches its board (Ready, Planning, Moving, Refused, Held, Fault, Not live, Planner offline, Permissive), high contrast works, hold-to-talk and spoken replies work, word-count test passes
- Gates: G7, G8, G9, G10

### U-10 Red Team, Timing, Connect
- Tasks: T-5.1 to T-5.5
- Files: web/src/screens/RedTeam.ts, Timing.ts, Connect.ts, scripts/trace.sh, tools/trace_parse.py, tests/attacks.yaml (full)
- Done when: Run all passes on the live VM; Timing shows real trace numbers with the caveat; Connect shows four live checks and only real boot log lines
- Gates: G5, G7, G8, G10

### U-11 Fuzz and replay (S1)
- Tasks: T-6.1
- Files: fuzz/fuzz_validate.c, tools/replay.py, armgate decision log format (inputs, tick, verdict)
- Done when: 10 minutes of fuzzing with 0 crashes (record the real input count); replaying a recorded gate.log through validate.c gives identical verdicts for every line
- Gates: G1, G2

### U-12 armwatch (S2)
- Tasks: T-6.2
- Files: src/armwatch/*, armsim brake path, armgate FAULT handling, R-MON-01 copy
- Inputs: OQ-5 answered
- Done when (live): with the -DGATE_FAULT_INJECT test build, an out-of-limit move is braked by armwatch within 20 ms and the UI shows Fault R-MON-01; the default build never sets the flag
- Gates: G3, G4

### U-13 Supervisor (S3)
- Tasks: T-6.3
- Files: src/supervisor/* or PLMS config
- Done when (live): slay paneld restarts it in under 1 s and the UI recovers from Not live; slay armgate is never restarted and the motor brakes
- Gates: G3, G4

### U-14 Hazards (S4, only after M2 on time)
- Tasks: T-6.4, T-6.5
- Files: src/armsim/sensors.c, simctl.c, src/common (R-HEAT-01, R-PROX-01, R-SNS-01), state line fields, web hazard layer, two limit bars, H01 to H03
- Inputs: context/2 section 6, context/3 rules 17 to 19; OQ-3 and OQ-4 answered
- Done when: H01 to H03 pass live; heat zone appears only when the reading is over the limit; a frozen reading holds the arm; no fire, smoke, water, sparks or "detect/learn" wording anywhere
- Gates: G2 to G5, G8, G10

### U-15 Event-driven telemetry (C1, last)
- Tasks: T-6.7
- Files: armgate notify handler, paneld
- Done when: paneld blocks until notified (pidin shows it blocked, not polling); frame rate and latency unchanged or better; no regression in G5
- Gates: G3 to G5

### U-16 Submission
- Tasks: T-7.1 to T-7.4
- Files: README.md, docs/devpost.md, media/
- Done when: final audit in tracker section 5 passes; submitted by Mon 14 Dec 20:00
- Gates: G10, G11

### U-17 Free targets and skills (upgrade 1)
- Tasks: T-8.1
- Files: host/bridle_host/planner/tools.py, skills.py, ik.py, claude.py, mock.py, prompts.py, tests/attacks.yaml (G01-G03), host/tests/test_skills.py
- Done when: scripts/test.sh passes; with PLANNER=mock each skill and one free target run live; with PLANNER=claude "Pour me some water" and a free point go through the gate, and one unsafe point is refused with the right rule
- Gates: G1, G2, G5, G6

### U-18 Objects in the scene (upgrade 2)
- Tasks: T-8.3
- Files: scene/objects.yaml, tools/gen_web_data.py, host/bridle_host/scene.py, host/bridle_host/generated/, host/bridle_host/planner/table.py, handling.py, tools.py, prompts.py, claude.py, mock.py, skills.py, actions.py, scene.py, ik.py, bridge/ws.py, bridge/attacks.py, tests/attacks.yaml (J02 scene, G04), host/tests/test_objects.py, web/src/console/objects.ts, Scene.ts, ArmView3D.ts, store.ts, web/test/objects.test.ts
- Done when: scripts/test.sh passes; with PLANNER=mock "bring me the spoon" and "pass me the remote" run end to end on the live VM, and the remote's fast approach is refused and replanned; with PLANNER=claude Claude names objects from the table list; the browser draws the objects and the held one follows the gripper
- Gates: G1, G2, G5, G6, G7

### U-19 Plan dry-run (upgrade 3)
- Tasks: T-8.5
- Files: src/common/validate.c, validate.h, proto.h, rules.h; src/armgate/resmgr.c, control.c, log.c, armgate.h; src/aiproxy/main.c; tests/harness/vcheck.c, tests/attacks.yaml (P01-P11), tests/test_plan.py; fuzz/fuzz_validate.c, fuzz/seeds; tools/replay.py; host/bridle_host/bridge/qnx_link.py, planner/actions.py, handling.py, skills.py, mock.py, replan.py, claude.py, prompts.py, tools.py; host/tests/test_dryrun.py
- Inputs: D-72
- Done when: scripts/test.sh passes; scripts/fuzz.sh 600 shows 0 crashes; live with PLANNER=mock "pass me the remote" is refused by the dry-run before the arm moves and replanned; one live plan where the dry-run ALLOW and the real run agree; slay armgate during dry-runs and the arm holds
- Gates: G1 to G4, G6, G10, G11

### U-20 Settings screen (upgrade 8)
- Tasks: T-6.10
- Files: web/index.html, web/src/settings/settings.ts, web/src/screens/Settings.ts, settings.css, screens.css; web/src/main.ts, console/Conversation.ts, Scene.ts, console.css, shell/shell.css, style.css; web/test/settings.test.ts, conversation.test.ts
- Inputs: D-73, board 09
- Done when: bun run build and bun test pass; scripts/test.sh passes from a clean clone; at Largest and in high contrast no screen scrolls sideways at 1280 px; no setting reaches the gate
- Gates: G11

### U-21 Audit and replay screen (upgrade 7)
- Tasks: T-6.8, T-6.3a, T-1.13 (fix)
- Files: src/common/sha256.c/h, chain.c/h; src/armgate/log.c; tools/replay.py; host/bridle_host/audit.py, app.py; scripts/fetch-gate-log.sh, check-pidin.sh; web/src/screens/Audit.ts, auditModel.ts, audit.css; web/src/console/Scene.ts (replay mode); tests/harness/chain_test.c, tests/test_log_chain.py, host/tests/test_audit.py, web/test/auditModel.test.ts
- Inputs: D-74, D-60, D-72, board 08
- Done when: scripts/test.sh passes from a clean clone; scripts/fuzz.sh shows 0 crashes; live on the VM the screen says Verified with the right count, replay says "N identical", and one flipped byte in the copy gives "Chain broken at record N" (docs/evidence/u21-audit.txt)
- Gates: G1, G2, G7, G11

### U-22 Random-scenario cross-check (upgrade 6, X-A)
- Tasks: T-8.6
- Files: src/armwatch/check.c, check.h, main.c; tests/harness/xc.h, xc_gate.c, xc_watch.c, crosscheck.c; scripts/crosscheck.sh; tests/test_crosscheck.py; docs/evidence/u22-crosscheck.txt
- Inputs: D-75, context/4 C rule 11
- Done when: scripts/test.sh passes; scripts/build.sh armwatch links; scripts/fuzz.sh 60 shows 0 crashes; counts for seeds 1 to 5 in the evidence file; any accepted-and-breached move saved to tests/regress/ with an xfail test and reported to the owner
- Gates: G1, G2, G10

### U-23 Illustrative sensor noise (upgrade 5, X-B)
- Tasks: T-8.7
- Files: src/armsim/sensor_model.c, sensor_model.h, sensors.c, armsim.h, resmgr.c; tests/harness/sensor_model_test.c; tests/test_sensor_model.py; tools/noise_demo.py; scripts/noise-demo.sh; docs/evidence/u23-sensor-noise.txt
- Inputs: D-77, D-62
- Done when: scripts/test.sh passes; IDEAL bit-identical to armsim before U-23; scripts/build.sh armsim links; live counts in the evidence file; attack cases run in IDEAL and once in REALISTIC with the results reported
- Gates: G1, G2, G5, G10

### U-25 Median of 3 sensor readings (D-78)
- Tasks: T-8.10
- Files: src/common/median3.c, median3.h; src/armgate/hazard.c, armgate.h; tests/harness/median3_test.c; scripts/test.sh; tools/noise_demo.py; docs/evidence/u25-median3.txt
- Inputs: D-77, D-78
- Done when: median3_test passes; scripts/build.sh armgate links; H01 to H03 as expected in IDEAL; the kettle check re-measured with REALISTIC noise and reported before and after
- Gates: G1, G2, G5, G10
