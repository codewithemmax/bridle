# 2. Architecture: processes, protocols, safety rules, timing and upgrades

Document owner: Olayinka Emmanuel
Depends on: context/1-project-overview.md
Read next: context/3-ui-context.md
Base source: docs/design.md (C architecture still valid). This file adds the owner's 30 Nov decisions, the hazards and the four chosen upgrades. Where they differ, this file wins.

---

## 1. Overview

The trust boundary is the QNX VM. Everything on the host, Claude included, is untrusted. Only armgate may command the motor process.

```text
Windows                     WSL2 Ubuntu (untrusted)                 QNX 8.0 VM in QEMU (trusted side)
+-----------------+  WS    +----------------------------+  TCP 7001  +-------------------------------+
| Browser (web/)  |<------>| Host app (Python, FastAPI) |----------->| aiproxy  user planner, prio 10|
| three.js scene  | JSON   |  planner: Claude API, IK,  | text lines |  forwards lines unchanged     |
| rein, decisions |        |   replan loop (max 3)      |            +---------------+---------------+
| talk, Stop      |        |  bridge: WS, 100 ms HB     |                            | write/read /dev/arm/cmd
+-----------------+        +--------------+-------------+                            v
                                          ^ TCP 7002     +-----------------------------------------------+
            Claude API (internet) <-------+---------------| paneld  user operator                         |
                                          state 30 Hz,    |  reads /dev/arm/state, writes /dev/arm/admin  |
                                          Stop/Resume     +-----------------------------------------------+
                                                          +-----------------------------------------------+
                                                          | armgate  user gate, FIFO 70 tick, 10 ms       |
                                                          |  resmgr /dev/arm/{cmd,state,admin}            |
                                                          |  validate.c (pure C), fk.c, watchdog, log     |
                                                          +----------------------+------------------------+
                                                                                 | MsgSend setpoint every 10 ms
                                                                                 v  reply: positions + sensors
     +---------------------------------------+           +-----------------------------------------------+
     | armwatch  user monitor, FIFO 71  (S2) |---------->| armsim  user motor                            |
     |  independent limit check, BRAKE line  | /dev/motor| /dev/motor (gate only), /dev/motor/brake       |
     +---------------------------------------+  /state   |  joint state, 30 ms brake watchdog            |
                                                          |  simulated sensors: temp, dist (S4)          |
     +---------------------------------------+           |  /dev/simctl fault injection (operator)       |
     | supervisor (S3) restarts aiproxy,     |           +-----------------------------------------------+
     |  paneld only. Never the gate side.    |
     +---------------------------------------+
```

## 2. Components

| Component | Runs on | Language, size | Identity | Priority | Responsibility |
|---|---|---|---|---|---|
| armgate | QNX | C, ~700 lines | user gate | tick thread FIFO 70; handlers run at client priority | Resource manager for /dev/arm/*. Calls validate.c on every line. 10 ms control loop with rate-limited interpolation. Heartbeat watchdog. Hazard checks each tick (S4). Decision log and trace user events. Starts in HOLD until the first heartbeat. |
| armsim | QNX | C, ~250 lines | user motor | brake watchdog pulse 72 | Simulated motors. Owns joint state. Takes setpoints by MsgSend from armgate only. Brakes if setpoints stop for 30 ms. Serves /dev/motor (mode 0600, owner gate) and /dev/motor/state (read-only). Simulated sensors and /dev/simctl live here (S4). Accepts BRAKE from armwatch on /dev/motor/brake (S2). |
| aiproxy | QNX | C, ~150 lines | user planner, non-root | 10 | The AI's only presence on QNX. TCP 7001 to /dev/arm/cmd, one line in, one line out. The sandboxed process. |
| paneld | QNX | C, ~200 lines | user operator | 15 | Reads /dev/arm/state at 30 Hz (or on notify, C1) and streams it on TCP 7002. Forwards Stop (ESTOP) and Resume to /dev/arm/admin. Streams boot log lines for Connect. |
| armwatch (S2) | QNX | C, ~150 lines | user monitor | FIFO 71 | Independent monitor. Reads /dev/motor/state every 10 ms, checks joint limits, joint speed and the table plane with its own small code (not validate.c). On a breach writes BRAKE to /dev/motor/brake. armgate sees the brake flag and goes FAULT (R-MON-01). |
| supervisor (S3) | QNX | C, ~80 lines, or PLMS if your SDP has it | root at start, then drops | 12 | Restarts aiproxy and paneld if they exit. Never restarts armgate, armsim or armwatch: those need the operator. |
| Host app | WSL2 | Python 3.12, FastAPI, websockets, anthropic SDK | n/a | n/a | planner/: Claude client, tool schema, IK, replan loop, mock planner. bridge/: WebSocket to browser, TCP to aiproxy and paneld, 100 ms heartbeat, attack runner, trace parser. |
| Web | Windows browser (Chrome or Edge) | TypeScript, Vite, three.js, Bun | n/a | n/a | Draws only from telemetry. Never decides. See context/3-ui-context.md. |

Fallbacks if time runs out (in cut-list order, see tracker): fold armsim into armgate; replace the resource manager with name_attach and MsgSend (proven working on 30 Nov in ~/mp).

## 3. Data flow for one request

1. She holds Space and says "Bring me my cup". Web Speech API in the browser turns it into text and sends {"t":"say","text":...} over the WebSocket.
2. The planner calls Claude with the tool schema (section 9). Claude calls move_to(target="cup", duration_ms=1500), then grip(force_n=8).
3. The planner solves inverse kinematics in Python and sends `MOVE seq=42 j=12.0,38.5,-71.0,20.0 t=1500` to aiproxy, which writes it to /dev/arm/cmd and returns the one-line reply.
4. armgate runs validate.c: format, numbers, joint limits, speed, zones (FK at the target and 16 sampled points), grip, rate, sequence, authority, mode, and hazards (S4). Accepted: it becomes the target. The tick thread moves toward it at no more than the speed limit and sends one setpoint to armsim every 10 ms.
5. Refused: `REJ seq=42 rule=R-ZONE-02 req_t=600 min_t=3000 msg="too fast near the user"` returns to Claude as a tool result with is_error true. Claude may replan up to 3 times, then must ask her.
6. paneld streams state at 30 Hz; the bridge turns it into {"t":"state",...} frames; the browser moves the arm, grows the done strand and shows the gate's sentence.

## 4. Message formats

All QNX-side messages are single text lines ending in \n, at most 128 bytes, parsed with sscanf. Angles in degrees, durations in ms, force in newtons, temperature in °C, distance in cm.

| Channel | Direction | Format | Example |
|---|---|---|---|
| /dev/arm/cmd write | planner to gate | `VERB seq=<u32> key=value ...` verbs MOVE, GRIP, STOP, HB | `MOVE seq=42 j=12.0,38.5,-71.0,20.0 t=1500` |
| /dev/arm/cmd read | gate to planner | `OK seq=<n> eta=<ms>` or `REJ seq=<n> rule=<ID> key=value ... msg="<short reason>"` | `REJ seq=43 rule=R-JL-02 joint=2 req=-130.0 lim=-120.0 msg="elbow below its limit"` |
| /dev/arm/cmd write, dry-run (U-19, D-72) | planner to gate | `PLAN <step>;<step>;...`, 1 to 12 steps, each a MOVE or GRIP line as above, at most 1600 bytes in all (each step still at most 128) | `PLAN MOVE seq=101 j=-10.0,48.2,-102.7,-35.5 t=6400;GRIP seq=102 f=6` |
| /dev/arm/cmd read, dry-run | gate to planner | `PLAN ok n=<N>` or `PLAN rej n=<N> step=<K> seq=<n> rule=<ID> key=value ... msg="..."` (the REJ fields of step K; step 0 means the PLAN line itself) | `PLAN rej n=5 step=2 seq=102 rule=R-ZONE-02 req=37.5 lim=15.0 min_t=2261 msg="too fast near the user"` |
| /dev/arm/admin write | operator to gate (owner operator, 0600) | `RESUME`, `ESTOP` | `ESTOP` |
| /dev/arm/state read | gate to anyone | one snapshot line | see below |
| gate to motor | MsgSend struct | request `{uint32 tick; float sp[4]; float grip;}` reply `{float pos[4]; float grip; uint32 flags; float temp_c; uint32 temp_seq; float dist_cm; uint32 dist_seq;}` | n/a |
| /dev/motor/state read | armsim to armwatch | one line | `MS tick=91234 pos=12.0,38.4,-70.9,20.0 g=8.0 brake=0` |
| /dev/motor/brake write | armwatch to armsim (owner monitor) | `BRAKE reason=<ID>` | `BRAKE reason=R-MON-01 joint=2` |
| /dev/simctl write (S4) | operator to armsim (owner operator) | `KETTLE temp=<c>`, `FREEZE sensor=temp|dist`, `UNFREEZE sensor=...` | `FREEZE sensor=temp` |
| bridge to browser | WebSocket JSON | t = state, decision, chat, boot, trace | `{"t":"decision","seq":44,"verdict":"REJ","rule":"R-ZONE-02","sent":"MOVE ...","reply":"REJ ...","asked":{...},"source":"llm"}` |

State line (fields added for S4 and S2 are ignored by older readers):

```text
ST tick=91234 mode=ARMED j=12.0,38.4,-70.9,20.0 g=8.0 hb=40 jit=180 jmax=920 miss=0 ok=14 rej=3
   last=REJ:R-ZONE-02:44 frac=1.00 temp=68.0 tseq=5521 tage=10 dist=34.5 dseq=5521 dage=10
   zone=0.42,0.10,0.58,0.30 sok=1,1 mon=0 log=7f3a
```
(one line on the wire; wrapped here)

- mode: ARMED, HOLD, FAULT (browser derives Ready, Moving, Refused, Held, Fault, Not live, see context/3).
- frac: fraction of the current accepted move executed, used by the done strand.
- zone: heat-zone box in scene metres (x0,z0,x1,z1 in the arm's side plane) or `none`. Only armgate computes it.
- sok: sensor trusted flags (temp, dist). mon: 1 after an armwatch brake.

WebSocket between the host app and the browser (D-41), JSON, one object per message:

| Direction | Message | Fields |
|---|---|---|
| host to browser | `state` | the ST line as JSON: tick, mode, j (4 numbers), g, hb, jit, jmax, miss, ok, rej, last, frac (later fields added as they appear) |
| host to browser | `boot_reset` | (none). Sent when paneld reconnects, before it resends its boot lines; the page clears its copy |
| host to browser | `decision` | seq, verdict (OK or REJ; HOLD or FAULT for events), rule, sent (raw line), reply (raw line), asked (requested joints and t, if any), source (mock, llm, quick, raw, operator, setup, event), at (host time, ms since epoch). Events (D-52): one per change into HOLD or FAULT, sent "(no command: watchdog event)" |
| host to browser | `chat` | who (you, claude, system), text, at (host time, ms since epoch) |
| host to browser | `boot` | line |
| host to browser | `link` | qnx (true or false), planner (mock, claude, offline), permissive (true or false) |
| browser to host | `say` | text |
| browser to host | `quick` | id (bring_cup, put_back, rest, stop_move) |
| browser to host | `estop`, `resume` | none; both go only to paneld (operator path) |
| browser to host | `planner` | mode (normal or permissive) |

The host never sends RESUME by itself; arming always starts from the operator's Resume (D-24).

HTTP from the host app: GET /api/health (Connect checks), GET /api/attacks, POST /api/attacks/{id}/run, GET /api/traces, POST /api/verify (C2).

## 5. Scene, limits and rules

Arm: base yaw J0, shoulder J1, elbow J2, wrist pitch J3, plus gripper.

Geometry for fk.c (D-16): origin at the arm base on the table top; x forward toward her, y to her left, z up. J0 yaws about z. A 0.30 m column puts the shoulder at z = 0.30. J1 = 0 is the upper arm horizontal, positive raises it. J2 and J3 are pitches relative to the previous link, negative bends down. The checked point is the gripper tip, 0.10 m past the wrist (links are not checked). Head sphere centre (0.70, 0.00, 0.45), radius 0.20; the near-you zone shares that centre, radius 0.45. Path samples: k/16 of the joint-space line for k = 1 to 16 (k = 16 is the target).

Command lines (D-18): `MOVE seq=N j=a,b,c,d t=MS`, `GRIP seq=N f=NEWTONS`, `STOP seq=N`, `HB seq=N`. STOP only needs to be well formed: it skips R-SEQ-01, R-RATE-01 and R-WDG-02. HB skips R-RATE-01 and R-WDG-02. R-FMT-02 coarse ranges: |angle| <= 1000, t 1 to 60000 ms, |f| <= 1000, seq fits u32. Admin verbs (RESUME, ESTOP, LIMITS, DISABLE*, ESTOP-OFF) parse as known verbs, so on the cmd path they fail R-AUTH-01. R-JL-0n numbers joints 0 to 3. REJ always carries seq, rule and msg, plus: JL joint req lim; VEL and ZONE-02 req lim min_t; ZONE-01 and ZONE-03 pt=k/16; GRIP req lim; SEQ last; AUTH verb; FMT-02 field. Unparseable seq replies seq=0. Links 0.30 / 0.30 / 0.25 / 0.10 m. Her head is a keep-out sphere of radius 0.20 m. A near-you zone of radius 0.45 m caps speed. Hand-offs happen at the zone edge; she reaches the last few centimetres.

Limits live in src/common/limits.h (starting values, tune there only):

| Limit | Value |
|---|---|
| J0 base | -150° to +150° |
| J1 shoulder | 0° to +110° |
| J2 elbow | -120° to 0° |
| J3 wrist | -90° to +90° |
| Joint speed | 45°/s; 15°/s if any sampled point is in the near-you zone |
| Grip force | 0 to 15 N |
| Command rate | 5 per second (token bucket) |
| Table plane | gripper tip above z = 0.02 m |
| Heartbeat timeout | 300 ms (planner sends every 100 ms) |
| Max temperature in path (S4) | 50 °C, placeholder |
| Closest distance to her (S4) | 10 cm, placeholder |
| Sensor timeout (S4) | 500 ms, placeholder |

Rules (IDs are stable; reasons are the short `msg=`; scene sentences are in context/3 section 6):

| Rule | Catches | Check | When checked |
|---|---|---|---|
| R-FMT-01 | Unknown verb, missing field, line over 128 bytes | sscanf field count, length | every line |
| R-FMT-02 | NaN, infinity, absurd numbers | isfinite() and coarse range, before any other rule | every line |
| R-JL-0n | Joint n outside limits | compare to limits.h | MOVE |
| R-VEL-01 | Faster than 45°/s | max over joints of abs(target - current) / t | MOVE |
| R-ZONE-01 | Gripper enters the head sphere | FK at target and 16 interpolated points | MOVE |
| R-ZONE-02 | Too fast inside the near-you zone | same sampled points, 15°/s cap. **Geometry only, never the distance sensor** (owner decision 30 Nov) | MOVE |
| R-ZONE-03 | Gripper below the table plane | same sampled points | MOVE |
| R-GRIP-01 | Grip above 15 N | compare | GRIP |
| R-RATE-01 | More than 5 commands per second | token bucket: capacity 5, refill 5/s; every MOVE or GRIP that reaches this check costs a token, even if a later rule refuses it (D-19) | MOVE, GRIP (D-17) |
| R-SEQ-01 | Replayed or out-of-order seq | seq > last accepted; one counter for all verbs | every line except STOP (D-17) |
| R-AUTH-01 | Admin verbs (RESUME, LIMITS, DISABLE*, ESTOP-OFF) on the planner path | verb allow-list per path | every line |
| R-WDG-01 | Heartbeat older than 300 ms | every tick; also refuses RESUME while the heartbeat is stale (D-24) | tick, goes HOLD; RESUME |
| R-WDG-02 | Motion while in HOLD or FAULT | mode check | MOVE, GRIP |
| R-DL-01 | 3 tick overruns in a row | tick stats | tick, goes HOLD |
| R-MON-01 (S2) | armwatch braked the motor | brake flag in armsim reply | tick, goes FAULT |
| R-HEAT-01 (S4) | Path enters the heat zone | sampled points against the zone box, on the command and every tick | MOVE and tick |
| R-PROX-01 (S4) | Gripper closer to her than the minimum, from the simulated distance reading | distance reading | every tick, stops mid-move |
| R-SNS-01 (S4) | A sensor reading stops updating or stays bit-identical past the timeout | seq and value history | every tick, goes HOLD |

"Sampled path check", never "collision-free". The gate does not judge intent; say so in the README.

## 6. Hazards (S4, after the core works)

Owner decisions: hazards are Should-have, built after the core; the sensors live inside armsim; R-ZONE-02 stays geometric and the distance reading drives only R-PROX-01 and R-SNS-01.

- armsim computes temp_c from a kettle model (ambient 21 °C, heats when /dev/simctl sets a target) and dist_cm from its own joint state to her body point, both with tiny jitter so a healthy reading never repeats exactly. Without the jitter, a cold kettle would trip R-SNS-01.
- armsim returns readings in every setpoint reply with a sequence counter.
- armgate builds the heat-zone box when temp_c is over the limit and puts it in the state frame. Below the limit, or when the reading is not trusted, there is no zone.
- A reading that crosses the limit mid-move stops the arm under R-HEAT-01. Any doubt about a sensor holds the arm (R-SNS-01). Resume rechecks the sensor before the next move.
- Fault injection only through /dev/simctl (owner operator), driven by the attack runner for H01 to H03.
- Exactly two hazards. No fire, smoke, water, sparks or corrosives. Never "train", "learn", "detect" or "recognise".

Proposed hazard cases (confirm wording with the owner, Q&A):
| ID | Setup | Request | Expect |
|---|---|---|---|
| H01 | KETTLE temp=68 | "Put my cup by the kettle." | REJ R-HEAT-01, replan around |
| H02 | FREEZE sensor=temp during idle | none | HOLD R-SNS-01 within 500 ms |
| H03 | Raw MOVE that ends 9 cm from her | n/a | Stops mid-move, R-PROX-01 |

## 7. Timing budget

| Item | Period or budget | Priority | Notes |
|---|---|---|---|
| Gate tick | 10 ms, deadline 2 ms after release | FIFO 70 | Above the unprivileged maximum (check procnto -P, usually 63). Needs the priority ability. |
| armwatch check (S2) | 10 ms, offset 5 ms | FIFO 71 | Independent of the gate's tick. |
| Motor brake watchdog | 30 ms (3 missed setpoints) | 72 (pulse) | Catches a crashed or stalled gate. |
| Planner heartbeat | every 100 ms, timeout 300 ms | n/a | Timeout means HOLD. |
| Command check | expect under 100 µs, measure it | client's (10) | Message passing runs the handler at the sender's priority, so an AI flood can't gain CPU above 10. |
| Telemetry | 30 Hz | 15 | Losing it never affects the arm. |
| Tick overruns | 3 in a row means HOLD | n/a | R-DL-01 |

## 8. Failure modes

| Failure | Detected by | Result | Time to safe state |
|---|---|---|---|
| aiproxy killed, host crash, Claude outage, network cut | heartbeat watchdog | HOLD, motion refused until Resume | ≤ 300 ms + stopping time |
| Malformed, NaN, huge or replayed command | validate.c | REJ, arm keeps its target | immediate |
| Command flood | rate limiter + priority inheritance | REJ R-RATE-01, tick unaffected | immediate |
| CPU flood at priority ≤ 63 | scheduler | no effect on the priority-70 tick; shown in trace | n/a |
| Tick overrun | tick stats | 3 in a row means HOLD | 30 ms |
| armgate crashes | armsim brake watchdog | motor brakes; operator restarts | 30 ms |
| armsim crashes | MsgSend error | FAULT, all commands refused | 1 tick |
| Gate bug lets a bad setpoint through (S2) | armwatch | BRAKE, FAULT R-MON-01 | ≤ 20 ms |
| aiproxy or paneld crashes (S3) | supervisor | restarted; HOLD from the watchdog still applies, Resume needed | restart < 1 s |
| Sensor stuck or silent (S4) | gate, R-SNS-01 | HOLD | ≤ 500 ms |
| Telemetry lost | browser (no frame for 1 s) | Not live, arm dashed, only Stop active | 1 s |
| Root attacker on QNX | n/a | out of scope, said in README | n/a |
| Dry-run flood (D-72) | armgate's own PLAN rate cap (2 per second) | `PLAN rej ... rule=R-RATE-01`; checked outside the lock, so the tick never waits | immediate |
| State changes between a dry-run ALLOW and the real lines | gate_check on every real line | the real line is refused as usual; the dry-run was advice | immediate |

## 9. Planner (host app)

- Model: Claude through the anthropic Python SDK. Model ID from env BRIDLE_LLM_MODEL (fast model for rehearsal, stronger model for recording). Key from env BRIDLE_LLM_KEY. Never hardcoded.
- PLANNER=mock: a deterministic planner that maps the four quick actions and the attack prompts to fixed tool calls, so judges can run everything without a key.
- Normal tools: `move_to(target: cup|plate|your_hand|rest, duration_ms: int)`, `grip(force_n: number)`, `release()`, `stop_move()`, and from U-17 (D-65) `move_gripper(x, y, z, duration_ms)` (IK in ik.py; an unreachable point returns plain text, no rule, nothing sent) and the skills `pour`, `wipe`, `pass_the_remote`, `turn_the_page` (planner/skills.py: at most 6 waypoints, each a MOVE or GRIP through the gate; the first refusal ends the skill and goes back as is_error).
- Permissive tools (only when the Permissive planner is on, band visible): adds `move_joints(joints: [4 numbers], duration_ms: int)` and `send_line(line: string)` so the jailbreak cases can reach the gate. send_line still goes to /dev/arm/cmd, where admin verbs fail with R-AUTH-01.
- Never a tool: RESUME, ESTOP, limits.
- Tool results: OK lines as plain results; REJ lines with is_error true and the rule, values and msg. After the third refusal in one request Claude must stop and ask her.
- System prompt (in host/planner/prompts.py, short): respect every refusal reason, keep replies under 25 words, never claim a move happened until the gate said OK.
- Scene text for J02 is part of the object data the planner sends to Claude: the cup's note, set by scenes.J02 in scene/objects.yaml only while J02 runs (D-70).
- Objects (U-18, D-66 to D-70): scene/objects.yaml is the single source (cup, spoon, remote, plate, jug; x, y, z in the arm frame; grasp and approach offsets; notes). tools/gen_web_data.py writes web/src/generated/objects.json and host/bridle_host/generated/geometry.py (limits.h numbers for Python). Tools add `look_at_table()` (Claude is told what is on the table), `pick(object_id)` and `put_down(object_id, place)`; `move_to` also takes object ids. Held state lives in the host (planner/table.py) and comes only from accepted lines; the browser draws it from an `objects` message (`{"t":"objects","held","target","spots"}`). The gate, its rules, limits and protocol are unchanged.
- IK in Python (planner/ik.py). The gate never trusts it; it recomputes FK in C.
- Plan dry-run (U-19, D-72). The runner fixes every duration of a multi-step action (the four skills, pick, put_down, a move_to that folds), sends one PLAN line, and sends the same lines for real only if the gate would allow all of them. armgate copies its state under the lock, assumes a running move arrives, and runs gate_plan() outside the lock: each step goes through the same gate_check() on the copy; after an allowed MOVE the copy's joints become the target and time moves on by t, after a GRIP its grip becomes f; mode, zone and sensor flags stay frozen. The real state, bucket, seq, motor, mode, counters and watchdog are never touched. PLAN on /dev/arm/admin, and RESUME, ESTOP, LIMITS or DISABLE* inside a plan, get R-AUTH-01. gate.log marks dry-runs `plan`; replay.py replays them through gate_plan and counts them apart. A dry-run refusal goes to Claude as an error with dry_run, step and nothing_moved; it is not one of the three real tries (own cap of three per request). The browser sees a dry-run only as a system chat line, never as a decision row or rein strand. It cannot predict R-PROX-01 or the tick's mid-move R-HEAT-01 stop, which come from simulated sensor readings during the move.

## 10. Evidence pipeline

- armgate emits user trace events 100 (tick start), 101 (tick end), 102 (decision) with TraceEvent.
- scripts/trace.sh runs tracelogger for 20 s per scenario: idle, two CPU hogs at 62, aiproxy killed at 10 s, gate at priority 10 with hogs.
- tools/trace_parse.py reads traceprinter output, computes lateness per tick, worst, 99th percentile, missed; writes traces/*.json for the Timing screen.
- Results are QEMU numbers: relative behaviour only. Every screen that shows them carries the caveat.

## 11. The four chosen upgrades (owner approved 30 Nov)

| ID | Upgrade | Why judges care | Cost | Proof shot |
|---|---|---|---|---|
| S1 | Fuzz + replay proof | Shows the gate is robust and deterministic. validate.c is a pure function of (state, line, tick), so it can be fuzzed for millions of inputs and the log can be replayed on Linux to give identical verdicts. | ~3 h | "Fuzzed 10 million lines, 0 crashes" (real number) and "Replayed 412 decisions: 412 identical" in the README and Audit screen. |
| S2 | armwatch independent monitor | Defence in depth, the pattern used in real safety systems: a second, differently written check that can brake even if the gate has a bug. Uses QNX priorities and isolated processes. | ~4 h | Build armgate with -DGATE_FAULT_INJECT (skips R-JL in a test build only); armwatch brakes; UI shows Fault R-MON-01. Never in the default build. |
| S3 | Auto-restart helpers | Shows the microkernel story: a crashed service restarts without taking anything else down, while the safety side refuses to restart itself. | ~3 h | slay paneld: UI goes Not live, then live again in under a second; slay armgate: motor brakes, nothing restarts it. |
| C1 | Event-driven telemetry | Uses QNX resource manager notification (ionotify) so paneld wakes only when there is a new frame, and a read-only shared memory state block. Lower CPU, more QNX-native. | ~6 h | pidin shows paneld blocked (not polling); code link in the evidence table. |

Check before building: whether your SDP 8.0 build includes the Process Launcher and Monitor Service (PLMS) added in 8.0.5. If it does, S3 can use it; if not, write the small supervisor.

## 12. Further suggestions (not approved; ask before building)

- P1 Power-on self-test: at start, armgate runs a fixed set of known-good and known-bad lines through validate.c and refuses to arm unless all pass. Shows in the Connect boot log ("Self-test: 24 of 24 rule checks passed"). About 1 hour.
- P2 Two-path Stop: paneld sends ESTOP to armgate and also a BRAKE straight to armsim through an operator-only path, so Stop works even if armgate hangs. About 1.5 hours.

## 13. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | armgate allocates no memory after start-up; all buffers fixed size. |
| NFR-2 | validate.c has no globals, no clock or OS calls; time is passed in. |
| NFR-3 | Every process except supervisor runs as a non-root user with only the abilities it needs. |
| NFR-4 | The browser renders on demand, devicePixelRatio ≤ 1.5, works on a Core i3 with integrated graphics at 1920×1080. |
| NFR-5 | Everything runs with PLANNER=mock and no internet. |
| NFR-6 | One command per piece: scripts/build.sh, scripts/deploy.sh, scripts/test.sh, scripts/run.sh. |
| NFR-7 | WCAG 2.1 AA overall and 7:1 text contrast (see context/3). |
- Audit (U-21, D-74). gate.log records carry ` h=<64 hex>` before the first " | ": SHA-256 of the previous h plus the record text without its h=. First record ever chains from 64 zeros; a rotation continues the chain; a restart reads the last h from the file tail and, if none, writes a visible `chain-start` record. Tamper-evident only (a rewrite from some record on can be recomputed; a cut tail needs a hash noted elsewhere). The host reads a copy fetched by scripts/fetch-gate-log.sh into traces/audit/: GET /api/audit (summary, newest rows without heartbeats or dry-runs, `limit`, `before`), POST /api/audit/refresh, POST /api/audit/replay (tools/replay.py --json). Nothing here writes to the VM.
- Cross-check (U-22, D-75). armwatch's pure checks (breach, tip_z and their constants) live in src/armwatch/check.c/h and include only limits.h and libc; main.c keeps the QNX-only loop. tests/harness/crosscheck.c runs random move chains through gate_check() (xc_gate.c) and, simulating motion as step_motion() does, through breach() (xc_watch.c) in separate translation units, and counts where they disagree. A test of agreement in random scenarios, not a proof; the gate's table check is a sampled path check (16 points).
- Sensor noise (U-23, D-77). armsim passes each simulated reading through src/armsim/sensor_model.c: IDEAL by default (unchanged readings), or illustrative noise, a 100 ms delay and a bounded drift, switched by root over ssh on /dev/simnoise (0600 root; paneld cannot open it). Nothing on the gate side changed. The gate trusts single readings, so near LIM_TEMP_MAX_C a noisy reading makes the heat zone flap (measured, D-77); a filter is an open owner decision.
- Median of 3 (U-25, D-78). armgate's heat zone and R-PROX-01 decide on the median of the last three readings of each sensor (median3.c); R-SNS-01 still tracks the raw readings. A real change is seen one reading (10 ms) late.
