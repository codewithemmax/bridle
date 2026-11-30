# 1. Project overview: thesis, scope, priorities and decisions

Document owner: Olayinka Emmanuel (Lead Architect, solo)
Read next: context/2-architecture.md
Baseline date: Mon 30 Nov 2026

---

## 0. Name and one-line thesis

**Bridle.** Claude proposes every move. A safety gate on QNX decides.

Tagline for Devpost: "An LLM plans the move. QNX decides if it's safe."

A bridle lets a rider guide a strong animal without letting it bolt. Here the strong, unpredictable thing is an LLM driving a robot arm, and the bridle is a small deterministic C gate on a real-time OS.

Working names that are now retired: "Gatekeeper Arm", "Handrail". Do not use them in code, UI or docs.

## 1. The problem

- LLMs are starting to plan physical actions for robots. They make mistakes and they can be talked into unsafe actions (direct jailbreaks, or instructions planted in scene text, called indirect prompt injection).
- Assistive arms work closest to the people least able to get out of the way: someone eating, drinking or reaching with limited mobility.
- A prompt or a fine-tune is not a safety boundary. A safety boundary has to sit below the model, check facts the model cannot argue with (numbers, geometry, timing, who is asking), and keep its deadlines even when the AI side crashes or floods the CPU.
- QNX is built for exactly that layer: a microkernel where drivers and services are isolated processes, message passing with priority inheritance, and predictable scheduling.

## 2. What Bridle is

- A simulated 4-joint arm with a gripper, beside a woman in a wheelchair at her kitchen table with her mug.
- She speaks ("Bring me my cup"). Claude, on the host, plans the move with tool calling.
- Every command crosses into the QNX VM as a text line and is checked by **armgate**, a C resource manager at /dev/arm. Allowed moves run at a capped speed through a separate simulated motor process. Refusals return a rule ID and a reason; Claude replans up to 3 times, then asks her.
- The browser shows the arm drawn only from QNX telemetry, the two-strand "rein" (what Claude asked versus what the gate allowed), and the gate's one plain sentence.
- QNX proof is visible: the resource manager, priorities, non-root users, the sandbox, and tracelogger timing.

## 3. System boundaries and honest scope

In: simulation in QEMU x86_64, a hosted Claude model, a browser UI on Windows, a sampled path check, two simulated sensors (heat and distance), relative timing evidence from QEMU.

Out, and said so in the README:
- Real hardware, real sensors, real motors.
- Safety certification. This is a demonstration of an architecture, not a certified system.
- Clinical or user testing with disabled people (unless sessions actually happen; then report them honestly).
- An attacker with root on QNX.
- Harm the rules do not describe (for example tipping a full cup). The gate checks numbers, not intent.
- Hard real-time numbers. QEMU timing shows relative behaviour only.

## 4. Scope and MoSCoW (decided)

Must have (the product does not exist without these):
- M1 validate.c: pure C rule checks, tested on Linux with gcc and pytest (R-FMT-01/02, R-JL-0n, R-VEL-01, R-GRIP-01, R-SEQ-01, R-RATE-01, R-AUTH-01).
- M2 armgate on QNX: resource manager /dev/arm/cmd, /dev/arm/state, /dev/arm/admin; 10 ms tick at SCHED_FIFO 70; interpolation at the speed limit; heartbeat watchdog to HOLD (R-WDG-01/02); RESUME and ESTOP on admin.
- M3 armsim: simulated motor, brakes if setpoints stop for 30 ms.
- M4 aiproxy (TCP 7001 to /dev/arm/cmd) and paneld (state at 30 Hz on TCP 7002, Stop and Resume to admin).
- M5 Host app (Python): Claude planner with tool calling, inverse kinematics, replan loop (max 3), 100 ms heartbeat, PLANNER=mock offline mode, WebSocket bridge.
- M6 Web console (TypeScript, Vite, three.js, Bun): scene with arm, rein, gate sentence; decisions; gate panel; conversation with hold-to-talk; quick actions; Stop.
- M7 R-ZONE-01/02/03 using forward kinematics in C with 16 sampled points.
- M8 Red Team screen driven by tests/attacks.yaml, including at least one jailbreak shot (J02 indirect injection).
- M9 QNX proof: non-root users per process, file modes, pidin priority shot, one tracelogger comparison.
- M10 README with a QNX evidence table, build and run steps, honest limits; 2:50 demo video.

Should have (build after the Musts work, in this order):
- S1 Fuzz and replay proof: fuzz validate.c on Linux; replay gate.log through validate.c and show identical verdicts. (Owner chose this upgrade.)
- S2 Independent safety monitor, armwatch (rule R-MON-01). (Owner chose this upgrade.)
- S3 Auto-restart for aiproxy and paneld only. (Owner chose this upgrade.)
- S4 Simulated hazards: heat at the kettle and distance to the person, living inside armsim; rules R-HEAT-01, R-PROX-01, R-SNS-01; attack cases H01 to H03. (Owner decision: after the core works.)
- S5 Timing screen and Connect screen.
- S6 QNX security policies (1.5-day timebox; fall back to POSIX users and modes).

Could have:
- C1 Event-driven telemetry: ionotify on /dev/arm/state and a read-only shared memory state block. (Owner chose this upgrade; it is last because it touches working code.)
- C2 Hash-chained decision log (SHA-256, OpenSSL from SDP 8.0) and the Audit and replay screen.
- C3 armgate and armsim started from the boot image before networking.
- C4 Settings screen beyond the minimum.

Won't have (this hackathon):
- Fire, smoke, water, sparks or corrosive hazards. Any "training" or "learning" of hazards.
- A local LLM. Real hardware. Dark theme. Multiple users or accounts.

Change control: anything not listed needs the owner's approval, recorded in the tracker's Decisions log.

## 5. People

| Persona | Who | What they need from Bridle |
|---|---|---|
| Amaka (primary user) | Uses a wheelchair, limited hand strength, low vision on tired days. Lives at home. | Speak a request and have the arm do it gently. Hear plainly when it won't and why. Stop it instantly. Large text, high contrast, voice, single switch. |
| Caregiver / operator | Family member or carer nearby. | Resume after a hold, see what happened, trust that the AI can't override the limits. |
| Hackathon judge | QNX engineer or embedded/robotics reviewer, limited time. | See QNX used for real within 30 seconds; see the gate hold under jailbreaks, crashes and CPU load; read honest claims; build and run it from the README. |

The persona name is a working label for docs. The UI never names her; it says "you".

## 6. Success measures for judging

- QNX is visible and proven by 0:30 in the video; the README evidence table links to files and functions.
- All 15 Red Team cases stop where expected on the live VM (12 core plus H01 to H03 if S4 ships).
- Timing comparison shows the gate at priority 70 keeps its tick under load while the gate at 10 misses (real trace numbers).
- A judge with QNX SDP 8.0 and WSL2 can run it with PLANNER=mock and no API key.
- Accessibility: AAA text contrast, 18 px reading size, keyboard and voice paths work.

## 7. Risks (short; full table in docs/design.md "Top risks")

| Risk | Mitigation |
|---|---|
| C and resource manager learning curve | Pure-C validate.c first; start armgate from the QNX resource manager example; fallback name_attach (already proven on 30 Nov). |
| 14 days, not 19 | Strict milestones and the cut list in the tracker. Four upgrades are Should/Could, not Must. |
| Claude refuses unsafe prompts, so jailbreak shows nothing | J02 indirect injection; permissive planner clearly labelled; raw cases skip the LLM. |
| API latency or quota from Lagos | PLANNER=mock, quick actions with fixed plans, record LLM shots when the link is good. |
| 8 GB RAM | VM 1 GB, WSL capped, no Docker, render three.js on demand, devicePixelRatio capped at 1.5. |
| Judges can't see QNX from text | Evidence table, QNX line in the top bar of every screenshot, QNX shell shots early in the video. |
