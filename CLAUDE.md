# Bridle: rules for every AI coding agent (CLAUDE.md)

Project: Bridle, a simulated assistive robot arm. Claude proposes every move; a C safety gate on QNX 8.0 decides whether it happens.
Event: QNX Global Hackathon on Devpost (qnx.devpost.com). Category: Robotics & Medical. Also aiming at Best use of QNX-specific Technologies.
Hard deadline: Tue 15 Dec 2026, 2:00 pm EST (20:00 Lagos). Internal submit: Mon 14 Dec 2026, 20:00 Lagos.
Owner and Lead Architect: Olayinka Emmanuel (solo). GitHub: codewithemmax.

These rules apply to Claude Code and any other agent or human working in this repo. When a rule here conflicts with a habit from training data, this file wins.

---

## Rule 0: Load context before writing code

Before you write, edit or delete any file, read in this order:

1. context/1-project-overview.md   (why, scope, MoSCoW, decisions already made)
2. context/2-architecture.md       (processes, protocols, rules, timing, failure modes, upgrades)
3. context/3-ui-context.md         (the Bridle design system, screens, states, copy)
4. context/4-code-standards.md     (layout, C/Python/TypeScript standards, build commands)
5. context/5-ai-workflow-rules.md  (session protocol, gates, the Q&A protocol)
6. context/6-progress-tracker.md   (WBS, schedule, status, decisions log, change log)
7. context/units.md                (work units with owned files and done-criteria)

Read only the sections you need after the first session, but always re-read section 1 of the tracker.

## Rule 1: Which source wins (old designs were replaced)

The project changed name and look. Older material is still in docs/ and some of it is superseded. Precedence, highest first:

1. The Decisions log in context/6-progress-tracker.md (answers the owner gave).
2. context/ files (this pack).
3. docs/design-handoff.md (the newest design handoff: tokens, states, hazards, build map).
4. docs/design/ canvas "Bridle - UI Design" and its board images (the visual source of truth).
5. docs/design.md ("Gatekeeper Arm" architecture doc). Still valid for the C architecture, message formats, timing, rules and failure modes. Its UI section (dark theme, cyan, E-STOP button, ghost arm, gauges, sparklines) is superseded. See context/3-ui-context.md section 9.

If two sources disagree and this order does not settle it, or something you need is missing, do not guess. Stop and ask using the Q&A protocol in context/5-ai-workflow-rules.md section 2.

## Rule 2: Honest scope (never break this)

- Everything is simulated: the arm, the motors and the sensors. QNX runs in QEMU on a laptop.
- Never write "safety-certified", "collision-free", "clinically tested", "real-time guarantee" or "detects/learns/recognises hazards". Say "sampled path check", "simulated sensor", "measured in QEMU, relative behaviour only".
- Sample numbers (timings, red-team results, audit counts, hashes) stay labelled "example run" until they come from a real trace or log.
- The browser never decides. Every verdict comes from armgate.

## Rule 3: The trust boundary

- Everything on the host (Python, Claude, the browser) is untrusted. Only armgate may command the motor.
- Limits are compile-time constants in src/common/limits.h. No command, setting, API or UI may change them at runtime.
- Claude's tools never include RESUME, ESTOP or anything on /dev/arm/admin.
- The emergency Stop goes through paneld to /dev/arm/admin, never through the planner.

## Rule 4: Toolchain and environment (verified on Mon 30 Nov)

- Host: Windows 11, WSL2 Ubuntu 24.04, 8 GB RAM laptop (Core i3). Keep everything light.
- QNX SDP 8.0 at ~/qnx800. Load it in every shell: source ~/qnx800/qnxsdp-env.sh
- QNX build: qcc -Vgcc_ntox86_64 ... ; programs that use sockets need -lsocket.
- The VM image lives outside the repo in ~/bridle-vm. Do not rebuild it unless asked. Boot it with scripts/run.sh (user-mode networking). Do not use mkqnximage --run: it uses a bridge (br0) that WSL does not have.
- Ports: host 2222 -> VM 22 (ssh/scp), 7001 -> aiproxy, 7002 -> paneld.
- Deploy order is always: slay the program in the VM, then scp, then start it. scp cannot overwrite a running binary.
- JavaScript and TypeScript: Bun only (bun install, bun add, bun run, bun test). Never npm, npx, yarn or pnpm.
- Python 3.12 in a venv at host/.venv. Install with pip inside the venv only.

## Rule 5: Testing is part of done

- Every gate rule has a test case in tests/attacks.yaml and a pytest that runs it against validate.c compiled with gcc on Linux.
- Show the command you ran and its real output before saying a task is done.
- C must build with -Wall -Wextra -Werror on both gcc (host tests) and qcc (QNX).
- TypeScript must pass bun run build and bun test.

## Rule 6: Secrets and licensing

- Never commit .env, API keys, the QNX licence, SDP files or the VM image. Only .env.example with placeholders.
- Run git status and git diff --cached before every commit.
- The repo needs an OSI licence file (see the open question in the tracker).

## Rule 7: Progress tracking is part of done

After every completed task:
1. Tick it in context/6-progress-tracker.md.
2. Append one row to the Change log: date, task ID, who, files touched, verification.
3. New work you discover gets a new task ID under the right epic. Do not do it silently.
4. A blocked task gets [!] and a one-line reason.

## Rule 8: Scope discipline

Build only what context/1-project-overview.md section 4 marks Must or Should, in the order of context/6-progress-tracker.md. Could-have items wait until every Must is done. Follow the cut list in the tracker when a milestone is more than a day late.

## Rule 9: Writing style

- Plain English, short sentences. No em dashes in docs, UI strings or commits.
- UI copy follows context/3-ui-context.md section 6 (sentence case, eight words or fewer for gate sentences).
- Conventional Commits: feat(gate): add R-VEL-01 speed check
