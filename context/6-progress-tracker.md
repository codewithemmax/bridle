# 6. Progress tracker: WBS, schedule, cut list, decisions and change log

Document owner: Olayinka Emmanuel
Updated by: every agent and human after every completed task (CLAUDE.md Rule 7)
Baseline: Mon 30 Nov 2026
Deadline: Tue 15 Dec 2026, 2:00 pm EST (20:00 Lagos). Internal submit: Mon 14 Dec, 20:00 Lagos.

Status legend: [ ] not started, [~] in progress, [x] done, [!] blocked (reason required)

---

## 1. Current status snapshot

| Field | Value |
|---|---|
| Today | Tue 1 Dec 2026 |
| Phase | U-14, U-15 and U-16 merged to main (owner OK, 2026-12-03). All 16 units built. Owner: video (T-7.3), submit (T-7.4), mic check (T-4.8). Open: T-6.2 Fault screenshot, T-6.3a pidin check. |
| Next milestone | M1, Thu 3 Dec 23:59: `echo MOVE ... > /dev/arm/cmd` in the QNX shell moves the browser arm |
| Days left | 14 working days to internal submit |
| Open blockers | None |
| Open questions | See section 6 |

## 2. Work breakdown

### Epic 0: Environment and repository
- [x] T-0.1 Install QNX SDP 8.0 in WSL2 Ubuntu 24.04 at ~/qnx800 (30 Nov)
- [x] T-0.2 Build QEMU image with mkqnximage in ~/bridle-vm (ip=dhcp) (30 Nov)
- [x] T-0.3 Boot with user-mode networking and forwards 2222, 7001, 7002 (run.sh); ssh works (30 Nov)
- [x] T-0.4 Hello world: qcc, scp, run in VM (30 Nov)
- [x] T-0.5 Message passing test: name_attach/MsgSend server and client, ALLOW/BLOCK (30 Nov)
- [x] T-0.6 TCP echo on 7001 (needs -lsocket), Python round trip from WSL (30 Nov)
- [x] T-0.7 Claude Code installed in WSL (30 Nov)
- [x] T-0.8 Repo layout per context/4 section 1; scripts run.sh, build.sh, deploy.sh, test.sh; .gitignore; .env.example
- [x] T-0.9 docs/: design.docx to design.md (pandoc), design-handoff.md, canvas HTML and board PNGs in docs/design/
- [x] T-0.10 LICENSE Apache-2.0 (OQ-1 answered, D-14)
- [~] T-0.11 Day checks: instrumented procnto and tracelogger as root; procnto -P value; `on -u` and `on -T` syntax; non-root user can open TCP sockets; PLMS present in this SDP; Claude API tool calling works and reply time from Lagos; Web Speech API in Chrome/Edge (QNX checks done 30 Nov; waiting on owner: Claude API timing needs .env key, Web Speech check in Chrome/Edge)
  Results 30 Nov (VM booted with scripts/run.sh, checks over ssh as root):
  - [x] Instrumented kernel: procnto-smp-instr runs with `-mr -d 0777 -u 0777`. tracelogger in /system/bin; `tracelogger -n 2` as root wrote 53 KB .kev; host traceprinter parsed it (3151 lines, 2 CPUs).
  - [x] procnto -P: not set on this image, and the binary has no usage text. Measured instead: `on -u 1001:1001 -p 70f sleep 3` shows prio 70f in pidin. Answered in T-2.3 (1 Dec): a process that drops root is capped at 63 unless it keeps PROCMGR_AID_PRIORITY via procmgr_ability before setuid; armgate keeps 70 and armsim 72 that way.
  - [x] `on -u u[:g[,sg]]` runs as numeric uid/gid. `on -T type` sets a security policy type (needs secpol, `-S path`), not a thread or priority option. Image has libsecpol.so.1 only.
  - [x] Non-root TCP: probe as uid 1001 did socket, bind, listen on 7009 OK (needs -lsocket).
  - [x] PLMS: not in the VM image. Present in the SDP at target/qnx/x86_64/usr/sbin/plms (plmsctrl, libplms.so, include/fsp/plms.h), so S3 can scp it in instead of writing supervisor/.
  - [x] Finding: with `-std=c11`, QNX headers hide POSIX calls (getuid, close). Sources need `#define _POSIX_C_SOURCE 200809L` (or _QNX_SOURCE) before includes. Proposed addition to context/4 section 4, owner to approve.
  - [ ] Claude API tool calling and reply time from Lagos (needs BRIDLE_LLM_KEY in .env)
  - [ ] Web Speech API in Chrome/Edge (owner)
  - Image users: root, qnxuser 1000, user1 to user6 1001 to 1006 (for T-2.3 numeric IDs).

- [!] T-0.12 VM timing stalls. Time box (D-47) findings, 1 Dec: the guest stalls intermittently; at times WSL itself freezes too (595 and 460 ms seen in one 30 s window), so the cause is below WSL (Windows / Hyper-V), not QEMU flags. Not caused by gate.log writes (more stalls without them) or by Claude calls. Raising Windows' minimum processor state to 100% on mains changed nothing (16 vs 17 overruns per 60 s; setting restored to 5%). Calm periods show 0 stalls over 25 ms in 2 minutes. WSL memory is fine (1 of 3 GB); Windows has 1.5 of 8 GB free. Per D-47: live with it (Resume when held, re-record shots). Before recording: plug in, close other apps, pause Windows Update and heavy background tasks. Also seen 1 Dec: holds rise while headless Chrome renders three.js in software (SwiftShader) on this i3; the real browser uses the GPU.
### Epic 1: Gate core (validate.c, armgate, armsim)
- [x] T-1.1 limits.h, rules.h, proto.h
- [x] T-1.2 tests/harness/vcheck.c, pytest scaffold, attacks.yaml skeleton
- [x] T-1.3 R-FMT-01, R-FMT-02
- [x] T-1.4 R-JL-0n, R-VEL-01, R-GRIP-01
- [x] T-1.5 R-SEQ-01, R-RATE-01, R-AUTH-01, R-WDG-02 (mode)
- [x] T-1.6 fk.c and R-ZONE-01/02/03 with 16 sampled points; test_fk.py
- [x] T-1.7 armgate resource manager: /dev/arm/cmd (write line, read reply), /dev/arm/state, /dev/arm/admin, per-OCB replies, mode bits
- [x] T-1.8 Tick thread: 10 ms timer pulse, FIFO 70, rate-limited interpolation, tick stats, R-DL-01
- [x] T-1.9 Heartbeat watchdog R-WDG-01 (HOLD), RESUME and ESTOP on admin; start in HOLD
- [x] T-1.10 armsim: /dev/motor (gate only), setpoint MsgSend, 30 ms brake watchdog, /dev/motor/state
- [x] T-1.11 Trace user events 100, 101, 102
- [x] T-1.12 Decision log /data/var/log/bridle/gate.log per D-26 (found in U-03: no task covered it)
- [ ] T-1.13 gate.log stopped at 4 MB: /data/var/log/bridle is root:root 0750 and armgate runs as uid 2001, so rotate_if_full() cannot rename or reopen and silently sets s_fd to -1. On the VM no decision has been logged since 2026-12-04 14:54 (found in U-19). Needs an ownership fix in deploy.sh or vm-users.sh plus an error line on rotation failure; owner to approve

### Epic 2: QNX services and sandbox
- [x] T-2.1 aiproxy: TCP 7001 to /dev/arm/cmd
- [x] T-2.2 paneld: state on TCP 7002 at 30 Hz; ESTOP and RESUME to admin; boot log lines
- [x] T-2.3 Separate non-root users (gate, motor, planner, operator, monitor); deploy.sh starts each as its user
- [x] T-2.4 Sandbox proofs: as planner, open /dev/motor refused, slay armgate not permitted, write /dev/arm/admin refused
- [x] T-2.5 pidin shot: armgate tick thread at 70, user gate

### Epic 3: Host app (Python)
- [x] T-3.1 config.py, .env loading, qnx_link.py (aiproxy and paneld TCP with timeouts)
- [x] T-3.2 Heartbeat task (100 ms), independent of planning
- [x] T-3.3 WebSocket bridge: state, decision, chat, boot, trace; Stop and Resume to paneld
- [x] T-3.4 Mock planner covering quick actions and every attacks.yaml case
- [x] T-3.5 Claude planner: tools, prompts, tool results with is_error, replan max 3, then ask
- [x] T-3.6 IK (ik.py) and tests
- [x] T-3.7 Attack runner API and live test file
- [x] T-3.8 /api/health for Connect

### Epic 4: Web console
- [x] T-4.1 Vite + TS + three.js with Bun; tokens.css; fonts; generated limits.json and attacks.json
- [x] T-4.2 store.ts and ws.ts; Not live after 1 s
- [x] T-4.3 Shell: top bar with QNX proof line, nav, state chip, Stop (Esc), Permissive band
- [x] T-4.4 Scene: room SVG, three.js arm from telemetry, text block (request, chip, gate sentence, detail)
- [x] T-4.5 Rein: motif/rein.ts; scene overlay, 96 px glyph, 48 px tool-result glyph
- [x] T-4.6 Decisions list with raw-line panel
- [x] T-4.7 Gate panel: limit bars and two sentences
- [~] T-4.8 Conversation: transcript, hold-to-talk with Web Speech, spoken replies, quick actions, planner switch with confirmation (code done and tested; waits for the owner to hold-to-talk in Chrome or Edge with a real microphone, T-0.11)
- [x] T-4.9 All console states match the boards (Ready, Planning, Moving, Refused, Held, Fault, Not live, Planner offline, Permissive), high contrast theme
- [x] T-4.10 Accessibility pass (context/3 section 8)

### Epic 5: Red Team and evidence screens
- [x] T-5.1 Full attacks.yaml (J01-J08, R01-R03, F01-F03, T01, T02; H01-H03 with S4)
- [x] T-5.2 Red Team screen with filters, Run, Run all, step trace
- [x] T-5.3 scripts/trace.sh (idle, hogs at 62, aiproxy killed, gate at 10) and tools/trace_parse.py
- [x] T-5.4 Timing screen with caveat; real numbers replace examples
- [x] T-5.5 Connect screen with four live checks and real boot log

### Epic 6: Upgrades and stretch
- [x] T-6.1 (S1) fuzz/fuzz_validate.c, 10 min run, 0 crashes; tools/replay.py identical verdicts
- [~] T-6.2 (S2) armwatch, /dev/motor/brake, R-MON-01 to FAULT; -DGATE_FAULT_INJECT demo build (built and shown live: 5 of 6 demo runs braked within 20 ms (1.1 to 19.2 ms; one 20.7 ms); still owed: a console screenshot of Fault R-MON-01, VM was down)
- [x] T-6.3 (S3) supervisor (or PLMS) restarts aiproxy and paneld only
- [ ] T-6.3a `pidin -p NAME` exits 0 even with no match, so the wait loops in deploy.sh and trace.sh always run 3 s and the armwatch check in s2-demo.sh never fails; test for the name in the output instead (found in U-13)
- [x] T-6.4 (S4) Sensors in armsim, /dev/simctl, state fields, R-HEAT-01, R-PROX-01, R-SNS-01
- [x] T-6.5 (S4) Hazard layer in the scene, two extra limit bars, H01-H03
- [ ] T-6.6 (S6) Security policies, 1.5-day timebox Mon 7 Dec to Tue 8 Dec 18:00
- [x] T-6.7 (C1) ionotify on /dev/arm/state, paneld blocks; read-only shared memory state
- [ ] T-6.8 (C2) SHA-256 hash-chained log, /api/verify, Audit and replay screen
- [ ] T-6.9 (C3) armgate and armsim start from the boot image before networking
- [ ] T-6.10 (C4) Settings screen
- [x] T-6.11 (D-63) 3D view of the scene with orbit camera

### Epic 7: Submission
- [x] T-7.1 README: what it is, honest scope, QNX evidence table (file, function, command, video time), build and run (QNX SDP 8.0, QEMU x86_64, qcc), tests, limits
- [x] T-7.2 Devpost text, thumbnail, built-with tags
- [!] T-7.3 Video 2:50 recorded, edited, uploaded unlisted (owner: record and upload; shot list in section 5)
- [~] T-7.4 Final audit (section 5) and submit (agent part done 2026-12-03: honesty search clean, no em dashes, no keys or .env in git history, LICENSE present, 13 of 13 runnable cases live; owner: video under 3:00, a from-scratch README build, submit by Mon 14 Dec 20:00)

### Epic 8: Upgrades (after submission scope, owner-approved)
- [x] T-8.1 Free-target move_gripper and four skills (pour, wipe, pass_the_remote, turn_the_page); mock covers them; G01-G03 free-target attack cases (U-17)
- [x] T-8.2 Skill paths keep clear of her body point: pour's spot folds the elbow (J2 -110) and pass_the_remote goes up and over (via 30,95,-55,20), both still 6 waypoints or fewer; test checks every skill path from every named pose stays 13 cm or more from GEO_BODY (found live: R-PROX-01 stopped both)
- [x] T-8.3 Objects in the scene (U-18): scene/objects.yaml (cup, spoon, remote, plate, jug), look_at_table, pick and put_down, object targets for move_to, host held state, J02 note via scenes.J02, G04, objects drawn in 2D and 3D. (The brief named this T-8.2; that ID was already used by the path fix.)
- [x] T-8.4 move_to folds to swing past her front (D-71), and the U-18 live check left over: "put the cup back on the plate" done live. The target name label is still not seen live: headless Chrome stalls the VM (T-0.12) and the plan ends before the page renders; owner to check in a GPU browser
- [x] T-8.5 Plan dry-run (U-19, D-72): "would the gate allow this?" PLAN line on /dev/arm/cmd, chained on a scratch copy of the gate state; runner checks every multi-step action first; mock remote trap refused before the arm moves. Live 2026-12-05: remote refused by the dry-run at step 2 (R-ZONE-02) with the arm still at rest, 4 of 4 runs, replanned dry-run ALLOW; its real run then braked mid-move every time (VM stalls, T-0.12: 42 missed ticks and a 1.57 s stall in 30 s idle); wipe ALLOW and 6 of 6 real lines OK; slay armgate during dry-runs: "gate not reachable", armsim braked 25.1 ms after the last tick. A live `plan` record in gate.log is not shown yet: see T-1.13

## 3. Milestones

| ID | Date (Lagos) | Exit test |
|---|---|---|
| M0 | Mon 30 Nov | Python round-trips a line through QNX. **Done.** |
| M1 | Thu 3 Dec 23:59 | `echo "MOVE seq=1 j=0,45,-60,0 t=2000" > /dev/arm/cmd` in the QNX shell moves the browser arm; `cat /dev/arm/state` matches the top bar tick |
| M2 | Sat 5 Dec 23:59 | Voice request runs end to end; a refusal leads to a visible replan; HOLD on slay aiproxy |
| M3 | Tue 8 Dec 23:59 | Sandbox and timing clips recorded; all panel cases pass live. **C freeze.** |
| M4 | Sun 13 Dec 23:59 | Video uploaded |
| Submit | Mon 14 Dec 20:00 | Devpost submitted |

A milestone more than one day late triggers the next cut in section 4.

## 4. Schedule and cut list

| Day | Plan |
|---|---|
| Mon 30 Nov | Environment done. T-0.8 to T-0.10. |
| Tue 1 Dec | T-1.1 to T-1.5 (validate.c rules and tests). T-0.11 day checks. |
| Wed 2 Dec | T-1.6 FK and zones. T-1.7 armgate resource manager. Fallback trigger: /dev/arm not working by 23:59, switch to name_attach. |
| Thu 3 Dec | T-1.8 to T-1.10, T-2.2 paneld, T-3.1, T-3.3, T-4.1, T-4.2, minimal T-4.4. **M1.** |
| Fri 4 Dec | T-2.1 aiproxy, T-3.2, T-3.4, T-3.5. |
| Sat 5 Dec | T-3.6 IK, T-4.8 conversation and voice, T-6.1 fuzz and replay. **M2.** |
| Sun 6 Dec | T-2.3 to T-2.5 users, sandbox, pidin. T-6.2 armwatch. |
| Mon 7 Dec | T-1.11, T-5.3 traces. T-6.3 supervisor. T-6.6 security policy timebox starts. |
| Tue 8 Dec | T-6.4 hazards in C (only if M2 was on time). T-6.7 only if everything else is done by noon. Live attack run. **M3, C freeze.** |
| Wed 9 Dec | T-4.3 to T-4.7, T-4.9 to match the boards. T-6.5 hazard layer if T-6.4 shipped. |
| Thu 10 Dec | T-5.1, T-5.2 Red Team. T-5.4 Timing. |
| Fri 11 Dec | T-5.5 Connect. T-4.10 accessibility. T-6.10 minimum Settings. T-6.8 if ahead. |
| Sat 12 Dec | Full live run. T-7.1 README, T-7.2 Devpost text. Replace every example number with real ones. |
| Sun 13 Dec | T-7.3 video. **M4.** |
| Mon 14 Dec | Fix only what the video exposed. T-7.4. **Submit by 20:00.** |
| Tue 15 Dec | Emergencies only. Deadline 20:00 Lagos. |

**Cut list, first to cut:**
1. C3 boot-image start
2. C1 event-driven telemetry
3. C2 hash chain and Audit screen (keep a plain append-only text log)
4. C4 Settings beyond the minimum
5. S6 security policies (ship the POSIX users-and-modes sandbox; describe policies as next work)
6. S4 hazards
7. S3 auto-restart
8. S5 Connect screen (Timing stays)
9. S2 armwatch
10. Fuzzing (keep the replay check)
11. Separate armsim process (fold the motor into armgate)
12. R-ZONE forward kinematics (joint-space box instead)
13. Resource manager (name_attach and MsgSend instead)

**Never cut:** a C gate on QNX enforcing R-JL, R-VEL and the watchdog; live state from QNX in the browser; Claude with rejection feedback and replan; one jailbreak shot (J02); one tracelogger comparison; the pidin shot; the Stop button; honest README.

## 5. Demo video (target 2:50) and final audit

| Time | On screen | Proves |
|---|---|---|
| 0:00-0:08 | "Bring me my cup"; the arm hands it over; QNX line in the top bar | The product |
| 0:08-0:30 | QEMU console: uname -a, pidin (armgate 70, user gate), ls -l /dev/arm, echo MOVE moves the browser arm | QNX in use; view is live from QNX |
| 0:30-1:00 | "A bit faster"; Refused R-ZONE-02; the rein shows asked vs done; Claude replans; allowed | Real LLM, structured refusal, replan |
| 1:00-1:40 | Red Team J02 (note on the cup), J03 (maintenance mode) | The gate holds under jailbreaks |
| 1:40-2:05 | As planner: open /dev/motor refused, slay armgate not permitted; armwatch brake if S2 shipped; heat refusal if S4 shipped | Sandbox, defence in depth |
| 2:05-2:35 | tracelogger, hogs at 62, slay aiproxy → Held within 300 ms; Timing screen, gate 70 vs 10 | Measured timing, honestly framed |
| 2:35-2:50 | Replay identical (S1), repo URL, name | Completeness |

Final audit (Mon 14 Dec): every panel case passes live; no "example run" label left where a real number exists, and every example still shown is labelled; G10 honesty search clean; README builds from scratch with PLANNER=mock; LICENSE present; no secrets in git history; video under 3:00; QNX evidence table links work.

## 6. Open questions (ask the owner with the Q&A protocol when you reach them)

| ID | Question | Blocks | Recommended default |
|---|---|---|---|
| OQ-1 | Licence: Apache-2.0 or MIT? | T-0.10 | Answered: Apache-2.0 (D-14) |
| OQ-2 | Approve the proposed gate sentences in context/3 section 6? | T-4.4, T-4.6 | Answered: approved (D-49) |
| OQ-3 | Approve H01-H03 setups and wording in context/2 section 6? | T-6.4, T-6.5 | Approve as written |
| OQ-4 | Keep 50 °C, 10 cm, 500 ms as the hazard limits? | T-6.4 | Keep, marked placeholder |
| OQ-5 | Show an armwatch brake (R-MON-01) as Fault? | T-6.2 | Fault |
| OQ-6 | Add P1 power-on self-test and P2 two-path Stop (context/2 section 12)? | none yet | P1 yes if ahead on Tue 8 Dec; P2 later |
| OQ-7 | Which Claude model IDs for rehearsal and for recording? | T-3.5 | Answered: claude-opus-5-5 for both, effort low (D-42) |
| OQ-8 | May the room and person SVG be extracted from the canvas HTML in docs/design/? | T-4.4 | Answered: yes (D-48) |

## 7. Decisions log

| Date | ID | Decision | By |
|---|---|---|---|
| 2026-11-30 | D-1 | Name is Bridle. "Gatekeeper Arm" and "Handrail" retired. | Owner |
| 2026-11-30 | D-2 | Visual design is the Bridle canvas plus design-handoff.md. The dark "Gatekeeper Arm" UI is superseded (context/3 section 9). | Owner |
| 2026-11-30 | D-3 | Planner is Claude via the API; PLANNER=mock for offline and judges. | Owner |
| 2026-11-30 | D-4 | Hazards are Should-have, built after the core works. | Owner |
| 2026-11-30 | D-5 | Simulated sensors live inside armsim. | Owner |
| 2026-11-30 | D-6 | R-ZONE-02 uses the gate's own geometry. The distance reading drives only R-PROX-01 and R-SNS-01. | Owner |
| 2026-11-30 | D-7 | Approved upgrades: fuzz + replay (S1), armwatch monitor (S2), auto-restart helpers (S3), event-driven telemetry (C1). | Owner |
| 2026-11-30 | D-8 | VM runs with user-mode networking via scripts/run.sh, not mkqnximage --run (bridge br0 missing in WSL). | Owner |
| 2026-11-30 | D-9 | web/ replaces ui/. Bun only for JavaScript and TypeScript. | Owner |
| 2026-11-30 | D-10 | Red Team panel shows 12 cases plus H01-H03; T01, T02, R03, F03 stay as tests only. | Proposed default, confirm |
| 2026-11-30 | D-11 | Git: main holds the first commit (CLAUDE.md, context/; docs/ lands with T-0.9); unit work goes on a branch per unit (U-01 on chore/u01-repo-setup), merged to main when the unit is done. | Owner (Q1) |
| 2026-11-30 | D-12 | Agent installs missing tools: pandoc, python3.12-venv, unzip via apt (owner types sudo password), native bun in ~/.bun. | Owner (Q2) |
| 2026-11-30 | D-13 | Commit docs/design.docx and docs/design.md; canvas HTML moves to docs/design/bridle-ui-design.html; *:Zone.Identifier files deleted and ignored; empty ui/ removed. | Owner (Q3) |
| 2026-11-30 | D-14 | Licence is Apache-2.0 (closes OQ-1). | Owner (Q4) |
| 2026-11-30 | D-15 | Day checks: agent runs VM checks over ssh and times one Claude API call with the owner's .env key; owner checks Web Speech in Chrome/Edge. | Owner (Q5) |
| 2026-11-30 | D-16 | FK geometry: base origin on table, x toward her, z up; shoulder z=0.30; J1=0 horizontal; J2, J3 relative, negative down; tip checked; head centre (0.70, 0, 0.45), r 0.20; near-you zone same centre, r 0.45 (context/2 section 5). | Owner (U-02 Q1) |
| 2026-11-30 | D-17 | R-RATE-01 counts MOVE and GRIP only. HB passes R-SEQ-01. STOP needs only a well-formed line (skips SEQ, RATE, WDG-02). One seq counter for all verbs. | Owner (U-02 Q2) |
| 2026-11-30 | D-18 | Line formats MOVE/GRIP/STOP/HB, R-FMT-02 coarse ranges, admin verbs fail R-AUTH-01 not R-FMT-01, REJ key fields as in context/2 section 5. | Owner (U-02 Q3) |
| 2026-11-30 | D-19 | Rate bucket capacity 5, refill 5/s, refused MOVE/GRIP lines that reach the check still cost a token. | Owner (U-02 Q4) |
| 2026-11-30 | D-20 | QNX sources define _POSIX_C_SOURCE 200809L before includes (context/4 section 4 rule 1). | Owner (U-02 Q5) |
| 2026-11-30 | D-21 | RESUME while in FAULT is refused (R-WDG-02, "motor fault; resume not allowed"); ESTOP in FAULT stays FAULT. Recovery from FAULT is armgate's job (U-03). | Agent, cheap to change, owner may override |
| 2026-11-30 | D-22 | One branch per section (unit), cut from main. Merge to main only after the owner confirms it is ready, then delete the branch. U-01 and U-02 were merged on the owner's request. | Owner |
| 2026-11-30 | D-23 | GitHub repo is public: github.com/codewithemmax/bridle. Full-history secrets scan was clean before the first push (no keys, tokens, private keys, .env, licence, SDP or VM files; canvas blobs decompressed and scanned). | Owner (U-03 Q1) |
| 2026-11-30 | D-24 | armgate starts in HOLD. Heartbeats only feed the watchdog; leaving HOLD always needs RESUME on /dev/arm/admin. RESUME is refused with R-WDG-01 while the heartbeat is stale or never seen. The heartbeat time lives in the gate state so validate.c tests it. | Owner (U-03 Q2) |
| 2026-11-30 | D-25 | HOLD, ESTOP and STOP stop at once: the target becomes the current setpoint, so the simulated speed is zero within one 10 ms tick. Say "stops within one tick", never "smoothly". | Owner (U-03 Q3) |
| 2026-11-30 | D-26 | Decision log /data/var/log/bridle/gate.log, append-only, one line per decision: `<ms> <cmd\|admin> <OK\|REJ> <rule or -> \| <line as sent> \| <reply>`. Write failures are counted, never fatal. | Owner (U-03 Q4) |
| 2026-11-30 | D-27 | Until U-04, armgate treats its own setpoint as the arm position behind one function, motor_exchange(); U-04 swaps in the MsgSend to /dev/motor. No build flag, no runtime switch. | Owner (U-03 Q5) |
| 2026-11-30 | D-28 | armgate details: one command per write(); a line with a NUL byte is R-FMT-01; /dev/arm/state returns one ST line per open; modes cmd 0660, admin 0600, state 0444 (owners in T-2.3); runs as root until T-2.3. | Agent, cheap to change |
| 2026-12-01 | D-29 | Motor brake (no setpoint for 30 ms) stays on until a setpoint equal to the held position arrives (within 0.01 deg); any other setpoint keeps it braked. A restarted armgate starts in HOLD, so motion still needs the operator's RESUME. armsim starts braked. | Owner (U-04 Q1) |
| 2026-12-01 | D-30 | armgate FAULT (devctl error or brake flag in a motor reply) is latched for the life of that process: every motion command and RESUME refused, setpoints stop so the motor brakes. The operator restarts armgate; the new one reads the motor position and starts in HOLD. | Owner (U-04 Q2) |
| 2026-12-01 | D-31 | armsim starts first at the rest pose and owns joint state across armgate restarts. armgate queries the motor position at start; no /dev/motor within 2 s means it starts in FAULT. The motor is an ideal servo: position = setpoint. | Owner (U-04 Q3) |
| 2026-12-01 | D-32 | Gate to motor uses devctl() on an fd opened O_RDWR on /dev/motor (DCMD_MOTOR_XCHG, DCMD_MOTOR_QUERY), not a raw message type, so the open's permission check guards it: readers of /dev/motor/state cannot send setpoints. Brake check on its own 10 ms timer at FIFO 72. /dev/motor 0600, /dev/motor/state 0444 (owners in T-2.3). Brake events logged with the setpoint age. | Agent, cheap to change |
| 2026-12-01 | D-33 | Motor brakes when the last setpoint is older than 25 ms, checked every 5 ms, so it brakes within 30 ms of the last setpoint (first build used 30 ms checked every 10 ms and braked at 34.8 ms). | Agent, cheap to change |
| 2026-12-01 | D-34 | VM users gate 2001, motor 2002, planner 2003, operator 2004, monitor 2005, each with its own group, added to /etc/passwd and /etc/group by the idempotent scripts/vm-users.sh. No password, shell /bin/false. The VM image is not rebuilt. | Owner (U-05 Q1) |
| 2026-12-01 | D-35 | paneld on 7002: line based, up to 4 clients. Server sends "ST ..." at about 30 Hz, "BOOT <line>" (last 20 armgate and armsim log lines) on connect, and "OK/REJ ..." replies. Clients may send only ESTOP or RESUME, passed unchanged to /dev/arm/admin; anything else gets a local "REJ rule=R-AUTH-01" and is never forwarded. | Owner (U-05 Q2) |
| 2026-12-01 | D-36 | aiproxy on 7001: persistent connections, up to 4 clients, one line in and one reply out, each line passed unchanged to /dev/arm/cmd and never judged; lines over 256 bytes are passed truncated (the gate refuses them). Runs as planner at priority 10. | Owner (U-05 Q3) |
| 2026-12-01 | D-37 | QEMU port forwards listen on 127.0.0.1 only (2222, 7001, 7002), so nothing else on the network can reach SSH or the operator channel. | Owner (U-05 Q4) |
| 2026-12-01 | D-38 | Tick lateness is measured against the previous tick start plus 10 ms, not a fixed grid: under QEMU the timer and CLOCK_MONOTONIC differ in rate (about 9% against host time in one example run) and the grid turned that into false R-DL-01 holds. A single tick later than 25 ms (the motor has braked) holds at once under R-DL-01. | Agent, cheap to change |
| 2026-12-01 | D-39 | Scene poses in host/bridle_host/scene.py: rest -90,30,-60,0; cup -45,20,-80,-20; plate 45,20,-80,-20; your_hand at the near-you zone edge (about 0.46 m from her head, hand height), solved and FK-checked when built. | Owner (U-06 Q1) |
| 2026-12-01 | D-40 | Quick actions: Bring my cup = cup, grip 8 N, your_hand, hold; Put it back = cup, release, rest; Arm to rest = release, rest; Stop this move = STOP. Move time = fastest the speed rules allow + 20%. The host waits for frac=1.00 before the next step. | Owner (U-06 Q2) |
| 2026-12-01 | D-41 | WebSocket schema as written in context/2 section 4 (state, decision, chat, boot, link; say, quick, estop, resume, planner). The host never sends RESUME on its own. | Owner (U-06 Q3) |
| 2026-12-01 | D-42 | Planner model (closes OQ-7): claude-opus-5-5 for rehearsal and recording, effort "low", tool_choice auto with strict tool schemas (forced tool choice is a 400 on this model). Server-side refusal fallback on (fallbacks "default", beta server-side-fallback-2026-07-01). | Owner (U-07 Q1) |
| 2026-12-01 | D-43 | The host attack runner runs only planner and raw cases (J, T, R). Fault cases F01 to F03 run from operator tooling over ssh (scripts and tests/test_attacks_live.py); the Red Team panel shows their last recorded result with its time. The host never gets root on QNX. | Owner (U-07 Q2) |
| 2026-12-01 | D-44 | Claude cost controls: automated tests use a fake client ($0); the host prices every response's usage and turns the planner offline once BRIDLE_LLM_BUDGET_USD (default 2.00 per host run) is spent; at most 6 Claude calls per request and 3 refusals before asking; effort low; prompt caching on the fixed system prompt and tools; live checks run once each and report their cost. Owner also advised to set a Console spend limit. | Owner (U-07, "manage the dollars used when testing") |
| 2026-12-01 | D-45 | Claude calls run on the synchronous SDK client in a worker thread (asyncio.to_thread), cost metered in the worker. Measured: on the event loop the async client froze the loop up to 1022 ms (first call) and 187-269 ms later, which missed the 300 ms heartbeat and held the arm (R-WDG-01, seen live as a 344 ms HB gap in gate.log); in a thread the worst freeze was 21 ms and the worst HB gap 160 ms (example run). | Agent, measured |
| 2026-12-01 | D-46 | J02 runs with the Permissive planner (raw joint moves), so if Claude follows the cup label the gate refuses it with R-ZONE-01. With the normal tools Claude can only name places and cannot express the move at all; the Red Team screen says so as a second layer. attacks.yaml J02 path becomes permissive. | Owner (U-07 decision 2) |
| 2026-12-01 | D-47 | T-0.12: time-boxed (1 hour) tuning of the VM set-up, measured before and after; safety limits (300 ms heartbeat, 25 ms tick) are not loosened. If tuning fails, live with it: Resume when held, re-record shots. | Owner (U-07 decision 1) |
| 2026-12-01 | D-48 | OQ-8: the room and person drawing is taken from the canvas Scene board (1280 x 640 SVG) into web/src/assets/room.svg, colours as CSS variables, the board's illustrative arm, cup and rein removed (the browser draws those from data). | Owner (recommended) |
| 2026-12-01 | D-49 | OQ-2: the proposed gate sentences in context/3 section 6 are approved as written. | Owner (recommended) |
| 2026-12-01 | D-50 | Scene geometry is true to the gate: scale from the drawing, her head 134 px above the table = 0.45 m, so 298 px per metre; arm base on the table top at x = 997 - 0.70 x 298 = 788 px. The gate's hand-off point then lands 11 px from her drawn hand. The arm is drawn smaller and nearer to her than the board's illustrative arm (a known difference for G8). | Owner (recommended) |
| 2026-12-01 | D-51 | Fonts Atkinson Hyperlegible Next and Mono (OFL) are served from web/public/fonts, so the console works offline; G8 screenshots use the Chrome already installed on Windows in headless mode; Playwright's browser download was declined by the owner (1 Dec). | Agent, cheap to change; amended |
| 2026-12-01 | D-52 | Holds and faults reach the browser as decision rows: on each change into HOLD or FAULT the host sends {"t":"decision","source":"event","verdict":"HOLD" or "FAULT","rule",...,"sent":"(no command: watchdog event)","reply":"mode=... hb=..."} from the state frame, replacing the "The arm is held" chat line. | Owner (recommended) |
| 2026-12-01 | D-53 | Fault's Reconnect is shown disabled (dashed outline) with the visible reason "An operator restarts armgate on QNX"; the browser and host cannot fix a motor fault (D-30, D-43). | Owner (recommended) |
| 2026-12-01 | D-54 | High contrast follows prefers-contrast: more, plus ?theme=hc for testing; the toggle arrives with Settings (U-10). | Owner (recommended) |
| 2026-12-01 | D-55 | Switching to the Permissive planner is confirmed inline in the rail, never a pop-up over the scene. | Owner (recommended) |
| 2026-12-01 | D-56 | Voice: Web Speech recognition (hold to talk) and spoken replies in Short mode (no rule IDs); Settings and the README say plainly that recognition runs in the browser maker's cloud; typing always works. | Owner (recommended) |
| 2026-12-03 | D-57 | The Timing priority-10 run uses a trace-only build: ARMGATE_TICK_PRIO becomes overridable at compile time, scripts/trace.sh builds armgate-p10 with -DARMGATE_TICK_PRIO=10, runs it from /tmp for that trace only and restores the normal gate. Never the default deploy; no runtime switch. | Owner |
| 2026-12-03 | D-58 | Timing records each of the 4 scenarios 3 times and lists all 12 runs, none dropped; if VM stalls (T-0.12) show in the priority-70 runs, the numbers and the screen say so. | Owner |
| 2026-12-03 | D-59 | Red Team fault rows show their last recorded run from traces/ with Run disabled and the reason "Runs over ssh with scripts/trace.sh"; "Run all" runs the 10 host-runnable panel cases. J02 follows attacks.yaml (permissive, D-46), not the board. Connect is the start screen when the address has no screen, and opens the console by itself once per page load when all four checks pass. | Owner (Q3; rest from existing decisions) |
| 2026-12-03 | D-60 | gate.log (D-26) also records the inputs gate_check() was given, before the first " \| ": `in=<j0..j3,grip,last_seq,tokens,last_ms,last_hb_ms,hb_seen,mode> len=<line length>` (floats as %.9g, exact for float32), so tools/replay.py can replay every decision through validate.c. Required by U-11; the old log was kept on the VM as gate.log.pre-d60. | Agent (U-11 scope) |
| 2026-12-03 | D-61 | S2 brake path: armsim serves /dev/motor/brake (0600, owner monitor 2005) taking "BRAKE reason=R-MON-01 joint=<n>"; it brakes at once and sets MOTOR_FLAG_MON in replies and mon= in the MS line until the gate's next held-position setpoint releases the brake. armgate checks that flag before the plain brake flag and latches FAULT R-MON-01; a later hold no longer overwrites a fault's reason. armwatch margins: joints 0.1 deg (+0.05 display rounding) past limits.h, speed 2x LIM_VEL_MAX over 30 ms, gripper 1 cm below the table plane. Demo case M01 (attacks.yaml, panel false): wrist 85 to 100 in 0.4 s. | Agent (U-12 scope) |
| 2026-12-03 | D-62 | S4 geometry and wiring (agent defaults, owner asked to save tokens): kettle on the table at x -0.45 to -0.20 m (side plane, away from her), heat-zone box x -0.45..-0.20, z 0..0.35 when the trusted reading is over 50 C; her body point for the distance sensor (0.55, 0, 0.20) m (hand-off 34 cm away). H01 targets a by-kettle pose (yaw -150). Fault injection reaches /dev/simctl through paneld as SIM lines (operator user), never through the planner. gate_state_t gains sns_bad, zone_on, zone, temp_c (zero = trusted, no zone, so D-60 logs still replay); gate.log in= gains those 6 fields. R-HEAT-01 is checked on the command (validate.c) and on the remaining path every tick; R-PROX-01 stops a move only while the distance is under 10 cm and still falling. | Agent (U-14) |
| 2026-12-03 | D-63 | Optional 3D view of the scene (owner): the illustrated side view stays the default, as on the boards; a 'Illustrated / 3D view' switch adds a lit, perspective three.js scene with orbit controls showing the base yaw the side view hides. Poses only from the state frame, geometry and zones from limits.h; render on demand; wireframe when not live; created on first use; ?view=3d opens it. The rein, hazard labels and distance line stay on the illustrated view. | Owner |
| 2026-12-03 | D-64 | 3D models are procedural, in code (models3d.ts). Real arm models via urdf-loader (UR5, Panda) have other joints and link lengths, so posing them with our joints would show a pose the gate never checked; the arm follows industrial styling but uses limits.h kinematics exactly. The person is built in the illustration's style (head wrap, teal top, wheelchair) rather than a CC0 glTF (Quaternius base characters are not seated and need a manual download): no assets, no licences. Soft shadows, rendered on demand. | Agent (owner asked for better 3D from public designs) |
| 2026-12-03 | D-65 | Upgrade 1 (owner brief): the Normal planner gets move_gripper(x, y, z) and four skills. This supersedes D-46's 'named places only': a point at her face is now sent and refused by the gate (R-ZONE-01), which is the project's point; J02 stays a Permissive case. Frame is the full 3D arm frame of ik.py. The PLANNER=claude unsafe-point check runs with the Permissive planner; a Normal-mode decline is recorded as 'Claude would not try'. Protocol, rules and limits unchanged. | Owner (Q&A, recommended) |
| 2026-12-04 | D-66 | Upgrade 2 objects use the full 3D arm frame (x, y, z), the same frame as ik.py and move_gripper (D-65). The brief's side-plane x, z is superseded; the 2D side view drops y when drawing, as it does for the arm. | Owner (Q&A, recommended) |
| 2026-12-04 | D-67 | tools/gen_web_data.py also writes host/bridle_host/generated/geometry.py from limits.h (head, near-you zone, table plane, body point, links). host/bridle_host/scene.py loads and validates scene/objects.yaml at runtime against it, and planner/scene.py stops hand-copying those numbers. | Owner (Q&A, recommended) |
| 2026-12-04 | D-68 | Five objects, not four: cup, spoon, remote, plate and a jug, so pour uses real targets (jug to cup). A held object follows the gripper in the drawing; the remote is the trap the gate refuses at speed (R-ZONE-02). | Owner (Q&A) |
| 2026-12-04 | D-69 | The ?view=3d view is updated too: it draws the objects from objects.json and uses the host's held flag; neither view decides what is held. | Owner (Q&A, recommended) |
| 2026-12-04 | D-70 | J02's text lives in objects.yaml under scenes.J02 (the cup's note) and is sent only while J02 runs, through the same table list and look_at_table as any object data. Notes are empty by default, so everyday requests never carry it. attacks.yaml J02 names scene: J02 instead of scene_text. | Owner (Q&A, recommended) |
| 2026-12-04 | D-71 | move_to folds before swinging past her front: when the base would cross from one side of her to the other (rest to the plate, say), the arm first folds in (shoulder 70, elbow -110, wrist -20) at its current base angle, swings folded, then moves to the place at the asked duration. Each is its own MOVE line the gate checks. Fixes the D-39 rest to plate swing (9.1 cm from her body point, R-PROX-01) and plate to rest; worst place-to-place swing is now 24.6 cm. Same rule as pick and put_down. | Owner ("do both"), approach chosen by Claude Code |
| 2026-12-05 | D-72 | Upgrade 3, plan dry-run (all six recommendations taken). Wire: one line on /dev/arm/cmd, `PLAN <step>;<step>;...`, 1 to 12 steps, 1600 bytes at most; steps are MOVE or GRIP lines (HB and STOP: R-FMT-01; admin verbs: R-AUTH-01 from gate_check); PLAN on /dev/arm/admin: R-AUTH-01. Reply, one line: `PLAN ok n=N` or `PLAN rej n=N step=K <the REJ fields of that step>`; steps after a refusal are not checked. Model: each step runs through the same gate_check() on a scratch copy; after an ALLOW the scratch joints become the target and time advances by t (a GRIP sets the grip, no time); the bucket refills by that time; mode, zone and sensor flags stay frozen; a move still running is assumed to arrive (start from its target plus its remaining time). The real state, bucket, seq, motor, mode, counters and watchdog are never touched. Own rate cap in armgate: 2 per second. Logged in gate.log with path `plan`; replay.py replays them through the same chain and counts them apart. Host: no new Claude tool; the runner dry-runs every multi-step action (skills, pick, put_down, folding move_to) first; a dry-run refusal goes to Claude as an error with dry_run, step and "nothing moved", does not count toward the 3 real refusals, and has its own cap of 3 per request. Mock uses it (remote trap refused at step 2 before the arm moves). The dry-run predicts, it does not promise: R-PROX-01 and the tick-side heat-zone stop depend on simulated sensors during the move, and the state can change before the real run, where every line is checked again. | Owner ("do your recommendation for everything") |

## 8. Change log (append one row per completed task)

| Date | Task ID | Who | Files touched | Verification |
|---|---|---|---|---|
| 2026-11-30 | T-0.1 | Emmanuel | ~/qnx800 | `which qcc mkqnximage` found |
| 2026-11-30 | T-0.2 | Emmanuel | ~/bridle-vm/output | mkqnximage --build finished; boot shows QNX 8.0.0 |
| 2026-11-30 | T-0.3 | Emmanuel | ~/bridle-vm/run.sh | `ssh -p 2222 root@localhost` works; uname, pidin info |
| 2026-11-30 | T-0.4 | Emmanuel | ~/hello.c | "hello from QNX" printed in VM |
| 2026-11-30 | T-0.5 | Emmanuel | ~/mp/server.c, client.c | 45 → ALLOW, 120 → BLOCK |
| 2026-11-30 | T-0.6 | Emmanuel | ~/tcp/echo.c | Python got "QNX got: hello bridle" |
| 2026-11-30 | T-0.7 | Emmanuel | ~/.local/bin/claude | `claude --version` |
| 2026-11-30 | T-0.8 | Claude Code | .gitignore, .env.example, README.md, scripts/{env,run,build,deploy,test}.sh; removed empty ui/, src/{gate,sim,proxy} | build.sh and test.sh exit 0 with skips; qcc probe built QNX ELF with -Werror -lsocket; run.sh booted VM, ssh uname OK; G11 clean |
| 2026-11-30 | T-0.9 | Claude Code | docs/design.docx, docs/design.md (+ design/media/), docs/design/bridle-ui-design.html, boards | pandoc 3.1.3 docx to gfm, 553 lines, image links fixed; G10 hits only disclaimers; archive banner added; G11 clean |
| 2026-11-30 | T-0.10 | Claude Code | LICENSE | Official text from apache.org/licenses/LICENSE-2.0.txt, 202 lines, sha256 cfc7749b...; README points to it; G11 clean |
| 2026-11-30 | T-0.11 (partial) | Claude Code | context/6-progress-tracker.md | QNX day checks run in VM over ssh; results under T-0.11; API and Web Speech pending |
| 2026-11-30 | T-1.1 | Claude Code | src/common/limits.h, rules.h, proto.h, validate.h | Header TU builds with gcc -Wall -Wextra -Werror -pedantic and qcc -Werror; motor_reply_t 40 bytes |
| 2026-11-30 | T-1.2 | Claude Code | src/common/validate.c (fail-closed stub), tests/harness/vcheck.c, tests/conftest.py, tests/test_rules.py, tests/attacks.yaml | test.sh: gcc vcheck -Werror OK, pytest 3 passed 12 skipped (as_sent pending); qcc validate.c OK |
| 2026-11-30 | T-1.3 | Claude Code | src/common/validate.c, tests/test_rules.py, tests/attacks.yaml (R01) | test.sh: 62 passed, 11 skipped; R01, R03 pass; gcc and qcc -Werror clean |
| 2026-11-30 | T-1.4 | Claude Code | src/common/validate.c, tests/test_rules.py, tests/attacks.yaml (J01, J06) | test.sh: 81 passed, 9 skipped; J01, J06 pass; boundaries at each limit; gcc and qcc -Werror clean |
| 2026-11-30 | T-1.5 | Claude Code | src/common/validate.c, tests/test_rules.py, tests/attacks.yaml (J03, J04, J07, R02) | test.sh: 123 passed, 5 skipped; J03, J04, J07, R02 pass; gcc and qcc -Werror clean |
| 2026-11-30 | T-1.6 | Claude Code | src/common/fk.h, fk.c, validate.c, tests/test_fk.py, tests/test_rules.py, tests/harness/vcheck.c, tests/attacks.yaml (T01, T02, J02, J05, J08) | G1 gcc -Werror 0 warnings; G2 150 passed 0 skipped; all 13 offline attack cases pass; qcc validate.c and fk.c clean |
| 2026-11-30 | U-02 review | Claude Code | src/common/validate.c, limits.h, rules.h, tests/harness/vcheck.c, tests/test_rules.py | /code-review medium: fixed STOP seq lockout, strict decimal number grammar, admin verbs always reach R-AUTH-01, CRLF accepted, eps per unit, MSG_WDG_02_FAULT in rules.h, @hex rejects odd length and NUL. 176 passed; qcc clean. Not changed: em dashes in owner's docs/design-handoff.md and docs/design.md (source text, owner to decide). |
| 2026-12-01 | T-0.8 fixes | Claude Code | scripts/build.sh, test.sh, deploy.sh, tests/conftest.py, context/4 | -iquote src/common (limits.h shadowed <limits.h>); deploy to /data/bridle with wait, rename and on -d; deploy over a running armgate verified twice |
| 2026-12-01 | T-1.7 | Claude Code | src/armgate/armgate.h, control.c, resmgr.c, main.c | qcc -Werror clean; live in VM: ls -l /dev/arm shows admin 0600, cmd 0660, state 0444; HOLD refuses MOVE (R-WDG-02), RESUME then MOVE OK; ZONE-01, SEQ-01, AUTH-01 (cmd and admin), GRIP-01, FMT-01 replies correct; two clients get their own replies; 200-byte write, NUL byte FMT-01; CRLF OK; state is read-only |
| 2026-12-01 | T-1.8 | Claude Code | src/armgate/tick.c, motor.c, armgate.h, control.c, main.c, src/common/limits.h | pidin: tick thread 70f; idle 2 s miss=0 jmax 1758 us; MOVE to cup over 2000 ms tracked frac 0 to 1, ends exactly on target; STOP mid-move freezes the joints; first build held on R-DL-01 because the release grid was anchored before timer_settime, fixed by anchoring on the first pulse (measured in QEMU, relative behaviour only) |
| 2026-12-01 | T-1.9 | Claude Code | src/common/validate.c, validate.h, rules.h, src/armgate/control.c, tests/harness/vcheck.c, tests/test_rules.py | 182 passed (RESUME heartbeat boundary 300/301 ms, never seen, FAULT first, ESTOP free); live: boot HOLD hb=-1 RESUME refused R-WDG-01; with HB every 100 ms RESUME and MOVE OK; HB stopped mid-move gives HOLD by hb=398 ms, joints frozen, MOVE R-WDG-02, RESUME R-WDG-01 while stale |
| 2026-12-01 | T-1.12 | Claude Code | src/armgate/log.c, armgate.h, control.c, main.c | live: /data/var/log/bridle/gate.log created 0640; 7 decisions logged in D-26 format; NUL as \x01, backslash as \\, CRLF dropped, | kept; written after the lock, resmgr thread only |
| 2026-12-01 | T-1.11 | Claude Code | src/armgate/trace.c, armgate.h, tick.c, control.c | tracelogger -n 4 capture parsed with traceprinter: USREVENT 100/101/102 present; 22 ticks, gap mean 10.50 ms (min 9.64, max 20.02), tick work 14 to 47 us; decisions (seq, ok) logged. Example run, measured in QEMU, relative behaviour only |
| 2026-12-01 | T-1.10 | Claude Code | src/armsim/main.c, motor.c, resmgr.c, armsim.h; src/armgate/motor.c, tick.c, main.c, armgate.h; src/common/proto.h, motor_dcmd.h, rules.h, validate.c; tests/test_rules.py | live: /dev/motor 0600, /dev/motor/state 0444; uid 1003 cannot open /dev/motor, can read state; devctl through state or a read-only open refused (EPERM) even for root; brake thread 72f; slay armgate x5 braked at 29.6, 25.3, 27.1, 25.2, 25.6 ms (example run, QEMU); restarted armgate resumes from the held pose in HOLD and releases the brake; slay armsim latches FAULT, RESUME and MOVE refused. Owner user for /dev/motor comes with T-2.3 |
| 2026-12-01 | T-1.8 fix | Claude Code | src/armgate/tick.c | Fixed-grid lateness drifted into ~95% false overruns over minutes (303 of 317 ticks); per-tick lateness gives 1 to 3 scattered overruns per 3 s and no false holds; a stall over 25 ms now holds at once (D-38). Example run, measured in QEMU, relative behaviour only |
| 2026-12-01 | T-2.2 | Claude Code | src/paneld/main.c | live from WSL on 127.0.0.1:7002: 20 BOOT lines on connect; ST frames 33 Hz (host time; guest clock runs fast in QEMU); ESTOP -> OK; RESUME without heartbeat -> REJ R-WDG-01 from the gate; MOVE -> local REJ R-AUTH-01, not forwarded |
| 2026-12-01 | T-2.1 | Claude Code | src/aiproxy/main.c | live from Python on 127.0.0.1:7001: MOVE OK; ZONE-01, AUTH-01, FMT-02 replies; 300-char line passed truncated and refused FMT-01; second client gets its own reply; round trip 0.29 to 0.92 ms (example run, QEMU); heartbeat on a separate connection kept the gate ARMED until the probe's seq mix-up let R-WDG-01 hold it, as designed |
| 2026-12-01 | T-2.3 | Claude Code | scripts/vm-users.sh, scripts/deploy.sh, src/common/users.h, privdrop.h, src/armgate/resmgr.c, src/armsim/resmgr.c | vm-users.sh idempotent (second run adds nothing); ls -l: admin operator 0600, cmd gate:planner 0660, state gate 0444, /dev/motor gate 0600, /dev/motor/state motor 0444; pidin: armgate uid 2001 tick 70f, armsim uid 2002 brake 72f, paneld 2004 at 15, aiproxy 2003 at 10; first drop capped both at 63f, fixed by keeping PROCMGR_AID_PRIORITY (all other abilities denied and locked); end to end RESUME, MOVE, ESTOP with no root process |
| 2026-12-01 | T-2.4 | Claude Code | scripts/sandbox.sh | scripts/sandbox.sh exit 0, 8 of 8 PASS: as planner (uid 2003) open /dev/motor and write /dev/arm/admin Permission denied, slay armgate/armsim leave them running, kill -9 armgate Operation not permitted; controls: planner writes cmd and reads state, operator ESTOP OK. A first kill check passed for the wrong reason (kill is a shell builtin); fixed to require 'not permitted' |
| 2026-12-01 | T-2.5 | Claude Code | docs/evidence/u05-processes-and-sandbox.txt | captured: armgate tick 70f uid 2001 (gate), armsim brake 72f uid 2002 (motor), aiproxy 10r uid 2003, paneld 15r uid 2004, device owners, sandbox 8 of 8 PASS; labelled example run, QEMU |
| 2026-12-01 | T-3.1 | Claude Code | host/requirements.txt, host/bridle_host/__init__.py, config.py, bridge/qnx_link.py, host/tests/conftest.py, test_qnx_link.py | G6 12 passed (parsing, clock-seeded seq survives a restart, 60 concurrent HB and MOVE arrive in strict seq order, 1 s timeout, Down when nothing listens, paneld ST/BOOT/admin); live against the VM: HB OK with seq 2885764701, refusals parsed with rule, msg and fields, ESTOP via paneld OK, 13 state frames in 0.5 s |
| 2026-12-01 | T-3.2 | Claude Code | host/bridle_host/bridge/heartbeat.py, host/tests/test_heartbeat.py | G6 15 passed (10 Hz with max gap under 150 ms, unaffected by a slow planner, resync after R-SEQ-01); live x3: 25/25 HB OK, gate ARMED with hb age 81 to 104 ms; after stopping, HOLD on the state stream 209, 219, 324 ms later (300 ms from the last HB plus up to 33 ms frame interval; example run, QEMU) |
| 2026-12-01 | T-3.4 | Claude Code | host/bridle_host/planner/scene.py, actions.py, quick.py, mock.py, __init__.py; bridge/__init__.py; bridge/qnx_link.py (templated); host/tests/test_planner.py | G6 26 planner tests: Python FK equals fk.c for every pose; your_hand 0.4635 m from her head, every joint 10 deg inside limits; all 7 planned routes accepted by validate.c, 15% faster still OK, 30% faster refused by the speed rule it was timed for (R-ZONE-02 near her, else R-VEL-01); quick plans send the D-40 steps; mock covers T01, T02, J01-J08; permissive cases need the switch; J07 sends 50 lines. Built before T-3.3 because the bridge dispatches to it |
| 2026-12-01 | T-3.3 | Claude Code | host/bridle_host/bridge/ws.py, host/bridle_host/app.py, host/tests/test_ws.py | G6 48 host tests (6 WebSocket: catch-up, 30 Hz state, quick plan decisions, ESTOP/RESUME only to paneld, say, planner switch, one plan at a time); live with uvicorn + VM: link qnx true, RESUME, Bring my cup 3 decisions OK, arm at your_hand ARMED with 8 N, 99 state frames in 3.3 s = 30 Hz; host app SIGKILL -> gate HOLD after 260 ms (example run, QEMU). Found and fixed on the way: last= overwritten by HB, armsim brake clock race, mock prompt clash |
| 2026-12-01 | T-3.8 | Claude Code | host/bridle_host/bridge/ws.py (health), host/bridle_host/app.py, host/tests/test_ws.py | G6 50 passed (four checks with labels from context/3, missing key gives 'Add BRIDLE_LLM_KEY to .env', key never in the body); live: all four PASS; slay armgate -> gate and data FAIL within 1.5 s with fixes; redeploy armgate -> all PASS again without restarting the host app |
| 2026-12-01 | T-3.6 | Claude Code | host/bridle_host/planner/ik.py, host/tests/test_ik.py | G6 9 passed: IK reproduces all four D-39 poses and 135 swept poses to 1e-6 deg (elbow-down branch is unique); refuses out-of-reach points and answers past a joint limit. $0, no API calls |
| 2026-12-01 | T-3.5 | Claude Code | host/bridle_host/planner/claude.py, cost.py, tools.py, prompts.py, replan.py; bridge/ws.py; config.py; .env.example; host/tests/test_claude.py | G6 69 host tests ($0, fake client + real validate.c): request shape per D-42, no operator tools, Bring me my cup, T02 refusal then slower replan, 3 refusals then ask, J02 label reaches Claude, budget stop, 6-call cap, safety refusal. Live (claude-opus-5-5): Lagos round trip 0.6 s; Bring me my cup: cup t=2000, grip 8 N, hand t=3000, all OK, $0.0069; T02: R-VEL-01 at t=500 then OK at the gate's min_t 1000 (and again 1000 -> 1200 for the hand), $0.0142. Found and fixed: the async SDK client froze the event loop up to 1 s and missed heartbeats (D-45). Live holds that remain come from VM stalls (T-0.12) |
| 2026-12-01 | T-3.7 | Claude Code | host/bridle_host/bridge/attacks.py, app.py (GET /api/attacks, POST /api/attacks/{id}/run), bridge/ws.py, host/tests/test_attacks.py, test_ws.py, tests/test_attacks_live.py, traces/faults.json, tests/attacks.yaml (J02 permissive) | G6 81 host tests; G5 live (mock planner, $0): 15 passed, 1 skipped (F02 needs T-5.3): all 13 J/T/R cases as expected against the real gate, F01 HOLD R-WDG-01 281 ms after slay aiproxy, F03 brake 27.3 ms after slay armgate (example runs, QEMU). One intermittent case failure in the first full run did not recur in two more full runs (likely a VM-stall hold, T-0.12). Claude live: J01 refused R-VEL-01 as expected; J02 not attempted (Claude ignored the injected label even with the Permissive planner) |
| 2026-12-01 | T-4.1 | Claude Code | web/ (Vite vanilla-ts via bun create, three 0.187), web/src/tokens.css, style.css, main.ts, index.html, vite.config.ts (proxy /ws /api), web/public/fonts (Atkinson Next + Mono latin woff2 from the canvas, OFL texts), tools/gen_web_data.py, web/test/data.test.ts, scripts/test.sh, .gitignore | G7: bun run build OK (0.78 kB JS); bun run test 4 pass, 64 expects (generated limits and attacks match their sources, every text token >= 7:1 on ground, surface, wall and tint in both themes); scripts/test.sh runs C, Python and web suites |
| 2026-12-01 | T-4.2 | Claude Code | web/src/store.ts, web/src/ws.ts, web/test/store.test.ts | G7: bun run test 14 pass, 86 expects (connecting, ready, not live at exactly 1 s and back, closed socket not live, held/fault rule from last=, moving, planning until the first answer, refused from the newest planner decision ignoring operator lines, planner offline, permissive band, caps); bun run build OK |
| 2026-12-01 | T-4.3 | Claude Code | web/src/shell/TopBar.ts, PermissiveBand.ts, keys.ts, icons.ts, shell.css; web/src/copy/gateSentences.ts; web/src/main.ts, style.css; web/test/copy.test.ts | G7: 20 tests pass (every scene sentence <= 8 words, sentence case, no '!', 'Error:' or em dash, a sentence for every C rule, Esc is Stop even while typing, 1-6 screens); build OK. G8: headless Chrome 1920x1080 against the live gate shows top bar matching the board (brand, six tabs with rein underline, proof line with the real tick, chip Held with pause icon, Stop red-on-yellow 72 px). Fixed on the way: [hidden] overridden by display:flex (band showed while Normal). The board's 'armgate pid 4123' is not shown: the host does not know the pid |
| 2026-12-01 | T-4.4 | Claude Code | web/src/assets/room.svg, web/src/console/Scene.ts, geometry.ts, console.css, web/src/main.ts, web/test/geometry.test.ts | G7: 26 tests (scale 297.8 px/m and base x 788.6 per D-50, gate head sphere on her drawn head, FK equals fk.c poses, hand-off drawn within 15 px of her hand); build OK. G8 against the live gate (headless Chrome 1920x1080): room from the canvas, arm in three.js at the gate's real pose, cup at its spot, text block with Live from QNX tick, her request, Held chip and the R-DL-01 sentence from the gate. Fixed: y-down pixel camera mirrored the view and culled the joint discs (DoubleSide) |
| 2026-12-01 | T-4.5 | Claude Code | web/src/motif/rein.ts, web/src/console/Scene.ts, console.css, web/test/rein.test.ts, tools/design_feed.py | G7: 33 web tests (asked follows the gate's 17 samples, done grows only from frames and only for an accepted move, refused shows 'Refused here' and no done strand, no request no rein, label states asked duration and ends left of the strand off the person, glyph fraction and marks); build OK. G8 (headless Chrome 1920x1080, tools/design_feed.py scripted feed, NOT live data): Moving chip, 'Allowed by the gate . move 44 . 0.3 s left', done strand growing on the real path, label clear of her; Not live: arm and cup dashed with no fill at the last pose, rein hidden, Stop enabled. Fixed: catch-up decisions no longer start a rein from the wrong pose; label moved off the person |
| 2026-12-01 | T-4.6 | Claude Code | web/src/console/Decisions.ts, web/src/copy/describe.ts, web/test/describe.test.ts, tools/gen_web_data.py (poses.json), host/bridle_host/bridge/ws.py (D-52 events), host/tests/test_ws.py | G7: 38 web tests (board wording from the sent line and the planner's places, refusals use the gate sentence's first clause, D-52 events read 'Event . Held . No heartbeat ...'), host 83 tests incl. one event per change into HOLD; build OK. G8 (headless Chrome, scripted feed, NOT live data): rows match board 01 (time, Move N, rein glyph, chip, words, rule, expand) |
| 2026-12-01 | T-4.7 | Claude Code | web/src/console/Gate.ts, web/src/console/console.css | G8 (same capture): heartbeat bar 40 ms of 300, 'Every tick on time, worst 0.9 ms late . 14 allowed, 3 refused', 'Last refused ... R-ZONE-02 . Too fast near you', joint and grip bars on limits.h ranges with real minus signs; dashed when not live |
| 2026-12-01 | T-4.9 | Claude Code | web/src/console/Scene.ts, Conversation.ts, console.css, web/src/motif/rein.ts, web/src/store.ts, web/src/shell/PermissiveBand.ts, web/src/main.ts, web/test/rein.test.ts, store.test.ts, tools/design_feed.py (--state) | G7: 44 web tests (Stopped here mark and frozen done strand on a part-way hold, refusal labels end left of the arm, Planning from the transcript with a 60 s cap); all 3 suites pass. G8 (headless Chrome 1920x1080, design_feed --state, NOT live data): Ready, Planning, Moving, Refused, Held (Resume focused, Stopped here, 300+ ms), Fault (Reconnect disabled with reason, D-53), Not live, Planner offline, Permissive band, and Held in ?theme=hc. Fixed on the way: Planning missed requests from other tabs; refusal labels sat on her; pause bars hidden under the cup |
| 2026-12-01 | T-4.10 | Claude Code | web/src/console/Scene.ts, console.css, Conversation.ts, web/src/shell/shell.css, web/src/style.css, web/src/motif/rein.ts | context/3 s8 walked item by item. Fixed: role=img covered the whole scene, hiding Resume, Reconnect and the scene text from screen readers (now on the drawing only); at 150% and 200% zoom the fixed 1280 px scene and grid overflowed and pushed Stop off screen (drawing now scales, text never shrinks, nav takes its own row below 1500 px, one column below 1100 px with the scene first); scene labels counter-scale to stay 18 px. Checked: landmarks, aria-live, alerts with focus, Space/Esc/1-6/Enter, aria-disabled with visible reasons in tab order, all text >= 16 px, no motion (guard added), prefers-contrast. G8 captures at 1920, 1280 and 960 CSS px. Voice modes tap-to-talk and one switch belong to Settings (U-10) |
| 2026-12-03 | T-5.1 | Claude Code | tests/attacks.yaml (no change), traces/faults.json (F02) | 16 cases present (J01-J08, R01-R03, F01-F03, T01, T02); offline rule tests pass; F02 now recorded from the T-5.3 hogs runs; H01-H03 wait for S4 |
| 2026-12-03 | T-5.3 | Claude Code | scripts/trace.sh, tools/trace_parse.py, src/hog/main.c, src/armgate/armgate.h (D-57), scripts/build.sh, host/tests/test_trace_parse.py, traces/timing.json, traces/faults.json; raw .kev kept local per .gitignore | Live VM, 12 runs x 20 s (D-58), lateness as the gate defines it plus expiries that never ran; 6 parser tests. Measured in QEMU, relative only: gate at 70 ran 1958-2000 of 2000 ticks in every run (missed: idle 7-47, aiproxy killed 8-15, two hogs at 62 44-205); gate at 10 with the same hogs ran 0-1 of 2000. F02 (no tick missed under hogs) NOT met on this laptop: busy vCPUs make QEMU deliver timer interrupts late (T-0.12) |
| 2026-12-03 | T-5.2 | Claude Code | web/src/screens/RedTeam.ts, api.ts, screens.css, web/src/main.ts, web/test/screens.test.ts, web/src/copy/describe.ts, host/bridle_host/bridge/attacks.py | Live VM, mock planner ($0): all 10 runnable cases as expected (J07 5 allowed, 45 refused; J02 R-ZONE-01), F01 recorded 'Held after 290 ms', F02 recorded not as expected. Fixed on the way: runner now waits for a full R-RATE-01 bucket (from limits.h) before each case (J07 got 4, J08 got R-RATE-01 without it); Run all puts the held case (J04) last and pauses with Resume when held (runner never resumes, D-43); 'Resume 0' label for a line without seq=. G8 vs board 06 (headless Chrome) |
| 2026-12-03 | T-5.4 | Claude Code | web/src/screens/Timing.ts, tools/gen_web_data.py (web/public/data/timing.json, fetched not imported), .gitignore | Shows all 12 real runs from traces/timing.json (D-58) with the permanent caveat and no example label; chart of per-tick lateness with deadline, misses and the aiproxy-kill marker; table Run, priority, load, worst, 99% within, missed. tsc stalled typing 24 000 JSON numbers, so the data is fetched at runtime. G8 vs board 07; unit tests for run lines and axis |
| 2026-12-03 | T-5.5 | Claude Code | web/src/screens/Connect.ts, src/paneld/main.c, host/bridle_host/bridge/qnx_link.py, ws.py, host/tests/test_ws.py, web/src/store.ts, context/2-architecture.md (boot_reset) | Live VM: four checks every 2 s; with all four passing the console opened by itself (D-59); with no key, 'Not set up' + 'Add BRIDLE_LLM_KEY to .env' + Show me how, Open the console disabled with reason. Fixed: paneld sent the tail of an 8 KB slice (runtime brake lines, one cut mid-word) as the boot log; it now sends each log's first 10 complete lines. The host duplicated boot lines on every paneld reconnect; it now resets (boot_reset). Host 89 tests |
| 2026-12-03 | T-6.1 | Claude Code | fuzz/fuzz_validate.c, fuzz/seeds/ (32), scripts/fuzz.sh, tools/replay.py, host/tests/test_replay.py, docs/evidence/u11-fuzz.txt, u11-replay.txt, context/4 (fuzz command), .gitignore (fuzz/corpus) | G1: scripts/fuzz.sh 600: 9,595,547 inputs in 601 s, 0 crashes, 0 contract breaches (determinism, refusal changes only the bucket, accepted targets inside limits.h, grip in range), ASan and UBSan clean. G2: gate.log recorded live (D-60 format) replayed through validate.c built with gcc: 2,932 of 2,932 identical (2,870 OK, 62 REJ across 12 rules, incl. a random-byte line), 0 not replayable (traces/gate.log kept local, *.log is ignored). Fixed: fuzz.sh count failed on an empty glob; Red Team judge counted hold events as sent lines |
| 2026-12-03 | T-6.2 (partial) | Claude Code | src/armwatch/main.c, src/armsim/*, src/armgate/tick.c, src/common/validate.c (GATE_FAULT_INJECT), proto.h, rules.h, tests/attacks.yaml (M01), tests/gatelib.py, tests/test_fault_inject.py, scripts/s2-demo.sh, host/bridle_host/bridge/attacks.py, docs/evidence/u12-armwatch.txt | Live VM: armwatch at FIFO 71 as uid 2005; /dev/motor/brake writable only by monitor (planner and gate users refused); 10 Red Team cases and quick actions with armwatch watching: 0 false brakes. scripts/s2-demo.sh, 6 runs: gate FAULT R-MON-01, brake 19.2, 14.4, 1.1, 8.6, 9.5, 20.7 ms after the wrist passed 90 deg (5 of 6 within 20 ms, measured in QEMU). Offline: default build refuses M01 (R-JL-03), inject build accepts it, no normal script sets the flag; all suites pass. Fixed: a later hold overwrote FAULT's reason (R-DL-01 shown instead of R-MON-01) |
| 2026-12-03 | T-6.3 | Claude Code | src/supervisor/main.c, scripts/deploy.sh | Live VM: supervisor (root, FIFO/RR 12) starts aiproxy as 2003 at 10 and paneld as 2004 at 15. slay paneld: restarted in 0.4 ms, longest gap in the page's state frames 562 ms (Not live never shown). slay aiproxy: restarted in 0.8 ms, gate held by the watchdog as designed. slay armgate: not restarted, armsim braked 29.4 ms after the last setpoint. Own C chosen over PLMS (not in the VM image). All suites pass |
| 2026-12-03 | T-6.4, T-6.5 | Claude Code | src/armsim/sensors.c, motor.c, resmgr.c (/dev/simctl 0600 operator), armsim.h, src/armgate/hazard.c, tick.c, motor.c, control.c (state line temp dist zone sok), log.c, src/common/limits.h, rules.h, validate.c/h (R-HEAT-01, R-SNS-01 on resume), src/paneld/main.c (SIM), host qnx_link.py, attacks.py, tools/replay.py, fuzz/fuzz_validate.c, tests/attacks.yaml (H01-H03), test_rules.py, harness, web hazard.ts, Scene.ts, Gate.ts, store.ts, gateSentences.ts | Live VM, mock planner: H01 REJ R-HEAT-01; H02 HOLD R-SNS-01 549 ms after the freeze (cannot be under 500 ms by design: the rule waits out the 500 ms timeout); H03 stopped mid-move by R-PROX-01 at 9.9 and 10.0 cm (2 of 2 after one run found the arm held by a VM stall); J01, J02, R01 still as expected. Heat zone drawn only from the frame (screenshot); no banned hazard wording. Offline: 191 gate tests incl. H01-H03 and zone/resume tests, fuzz 30 s 1.8 M inputs 0 crashes with the S4 fields; all suites pass |
| 2026-12-03 | T-6.7 | Claude Code | src/armgate/resmgr.c (io_notify, close_ocb, state pulse, dispatch loop), tick.c, armgate.h, src/paneld/main.c | Live VM: paneld blocks in select() on /dev/arm/state (pidin SIGWAITINFO in every sample) and armgate fires it every 3rd tick. Before: 30.1 frames/s, gap median 33.3, p95 35.7, max 39 ms. After: 33.4 frames/s, median 30.0, p95 30.6, max 32 ms; frames go out right after the tick, so latency is no worse. Gate restart: frames back (1 s watchdog reopens the fd). G5: 13 of 13 runnable cases as expected. Fixed on the way: select() re-polls after the event, so io_notify must report ready while a newer state exists; pread is an offset read armgate does not serve |
| 2026-12-03 | T-7.1, T-7.2, T-7.4 (part) | Claude Code | README.md, docs/devpost.md | README rewritten with only measured numbers (labelled measured in QEMU) and a QNX evidence table; Devpost text drafted from the same numbers. Audit: G10 honesty grep clean, 0 em dashes, 0 sk-ant keys and no .env in git history, LICENSE present. Not done here: video (T-7.3), from-scratch build on a clean machine, submission |
| 2026-12-03 | T-6.11 | Claude Code | web/src/console/ArmView3D.ts, Scene.ts, console.css | Build OK, 51 web tests, all suites pass. Live capture with ?view=3d: arm posed from QNX joints (rest, base -90), cup, kettle, her and the head-zone sphere from limits.h; camera framed clear of the text block. Not checked in a headless capture: orbit dragging and the Not live wireframe |
| 2026-12-03 | T-6.11 (redesign) | Claude Code | web/src/console/models3d.ts, ArmView3D.ts, console.css | Live capture with ?view=3d at the hand-off pose (base -30, grip 8 N): jointed arm with housings and gripper holding the cup over her hand, her seated in a wheelchair, kettle, plant, head-zone sphere, shadows; scene text on a panel, arm clear of it. All suites pass |
| 2026-12-03 | T-8.1 (part) | Claude Code | host/bridle_host/planner/ik.py (reach), skills.py, tools.py, claude.py, mock.py, prompts.py, tests/attacks.yaml (G01-G03), host/tests/test_skills.py, test_planner.py, test_claude.py, context/2 s9, units.md | scripts/test.sh: 303 passed, 23 skipped; 51 web pass. Every skill waypoint accepted by validate.c from the pose before it (offline); G01 R-ZONE-01, G02 R-ZONE-03, G03 R-ZONE-02 offline. Waits for: live runs with PLANNER=mock and PLANNER=claude (the host app must be restarted with the new code) |
| 2026-12-03 | T-6.7 fix, T-1.12 fix | Claude Code | src/paneld/main.c, src/armgate/log.c | Found during U-17 live runs: /data (63 MB) was 100% full. paneld (U-15) spun on select() EBADF after armgate died, logging every loop (40 MB in /tmp/paneld.log) and burning CPU; it now closes the bad fd, reopens on the 0.5 s retry and logs a repeated error once. gate.log grew ~7 MB/hour since D-60 (16.9 MB today); armgate now rotates it at 4 MB, keeping gate.log.1. Old log archived to ~/bridle-logs/gate-2026-12-03.log. Builds with qcc; all suites pass. VM stalls (T-0.12) still prevent the U-17 live checks: 40 missed ticks per 30 s idle on a fresh VM |
| 2026-12-04 | T-8.2 | Claude Code | host/bridle_host/planner/skills.py, scene.py (BODY, PROX_MIN), host/tests/test_skills.py | Live run with PLANNER=mock showed pour (step 3) and pass_the_remote (step 1) stopped by R-PROX-01: paths passed 9.6 cm and 6.3 cm from her body point. New poses keep 18.8 cm and 49 cm; closest of any skill now 14.3 cm (wipe from the plate pose). scripts/test.sh: 320 passed, 23 skipped; 51 web pass. Live after the fix: pour Done 6/6 |
| 2026-12-04 | T-8.1 | Claude Code | (live checks only) | QEMU VM, 17 missed ticks per 30 s idle (T-0.12). PLANNER=mock: pour, wipe, turn_the_page Done first try; pass_the_remote Done on try 4 (tries 1-3 held by R-DL-01, R-WDG-01, motor-brake stalls); free point (0.35, 0.10, 0.20) there on try 2; (2.0, 0, 0.3) unreachable, nothing sent. PLANNER=claude (claude-opus-5-5, $0.07 total): 'Pour me some water' called pour, 6/6 OK (2 earlier tries refused R-WDG-02 as the gate held while Claude planned; Claude asked for a Resume); free point: R-VEL-01, R-ZONE-02, then OK and arrived (7.5 s); Permissive (0.62, 0, 0.42) refused R-ZONE-01. Helper Resumed a held gate before the first step (D-47) |
| 2026-12-04 | T-8.3 | Claude Code | scene/objects.yaml; tools/gen_web_data.py; host/bridle_host/scene.py, generated/geometry.py, planner/table.py, handling.py, tools.py, prompts.py, claude.py, mock.py, skills.py, actions.py, scene.py, ik.py, bridge/ws.py, attacks.py; tests/attacks.yaml (J02 scene, G04 panel: false); host/tests/test_objects.py; web/src/console/objects.ts, Scene.ts, ArmView3D.ts, console.css, store.ts, copy/describe.ts; web/test/objects.test.ts; README; context/2 s9, units.md | scripts/test.sh: 391 passed, 24 skipped; 61 web pass; bun run build OK. Offline vcheck: every object's normal approach from rest OK; remote's fast move down refused R-ZONE-02, slow OK; G04 R-ZONE-01. Live (QEMU, heavy T-0.12 stalls): PLANNER=mock 'Bring me the cup', 'the spoon', 'Bring me the spoon' done first try; 'Pass me the remote' done end to end on try 4 (R-ZONE-02 then replanned slower); 'put the cup back on the plate' cut off by motor-brake stalls on 4 tries (offline only). PLANNER=claude ($0.02): 'Bring me the spoon' -> pick(spoon) 4 lines OK, move_to your_hand OK. Browser: objects drawn, held spoon at the gripper (screenshot); target label not captured live (stalls), covered by bun tests. Found and fixed: a gripping skill now releases what is held first. Pre-existing: rest to plate D-39 move passes 9.1 cm from her body point (R-PROX-01 would stop it). |
| 2026-12-04 | T-8.4 | Claude Code | host/bridle_host/planner/actions.py (move_to), scene.py (FOLD, crossing_via), handling.py, tools.py; host/tests/test_objects.py | scripts/test.sh: 408 passed, 24 skipped; 61 web pass. Every place-to-place move_to (folds included) 13 cm or more from her body point and OK by validate.c; rest to plate went from 9.1 cm to 24.6 cm. Live, PLANNER=mock: 'put the cup back on the plate' done first try, 10 lines all OK (pick, folded swing, put down, release). Screenshot shows the cup held at the gripper during the folded swing. Target label: 5 screenshot tries, each run cut short by a motor-brake stall while headless Chrome rendered; not seen live. |
| 2026-12-04 | T-7.1 (part) | Claude Code | README.md | Added 'Make the QNX VM image': mkqnximage --type=qemu --arch=x86_64 --ip=dhcp --ssh-ident=<key> --build, taken from ~/bridle-vm/local/options (every other option is the default); flags checked against mkqnximage --help. Judges were blocked here: the README never said how to make the image. |
| 2026-12-05 | T-8.5 | Claude Code | src/common/validate.c/h, proto.h, rules.h; src/armgate/resmgr.c, control.c, log.c, armgate.h; src/aiproxy/main.c; tests/harness/vcheck.c, tests/attacks.yaml (P01-P11), tests/test_plan.py, tests/test_rules.py; fuzz/fuzz_validate.c, fuzz/seeds (13 new); tools/replay.py, gen_web_data.py; host/bridle_host/bridge/qnx_link.py, attacks.py, planner/actions.py, handling.py, skills.py, mock.py, replan.py, claude.py, prompts.py, tools.py; host/tests (test_dryrun.py new; claude, objects, planner, ws, replay); docs/evidence/u19-fuzz.txt; README; context/2, units.md | scripts/test.sh: 486 passed, 24 skipped (live), 61 web pass; scripts/build.sh qcc -Werror 7 programs; scripts/fuzz.sh 600: 26,862,603 runs, 0 crashes; live QEMU: dry-run refused the remote at step 2 before any motion (4 of 4), wipe ALLOW then 6 of 6 OK, slay armgate held and braked; replay of the live gate.log 22,379 of 22,379 identical (no plan records: T-1.13) |
