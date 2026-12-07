# Devpost submission text (T-7.2)

Paste into qnx.devpost.com. Category: Robotics & Medical. Also entered for Best use of QNX-specific Technologies. Thumbnail: `docs/design/boards/14-devpost-thumbnail.png`.

## Tagline

Claude proposes every move. A C safety gate on QNX 8.0 decides whether it happens.

## Inspiration

Assistive arms could give people who use wheelchairs more independence at the table. A language model makes them easy to talk to, but a model can be talked into anything. We wanted the model to be helpful and the arm to stay safe even when the model is wrong or attacked.

## What it does

You say "Bring me my cup". Claude plans the moves and sends them as plain lines. Every line goes to `/dev/arm/cmd`, a QNX resource manager, where armgate checks joint limits, speed, the space around your head, the table, grip force, sequence, rate and authority, then moves the simulated arm or refuses with a rule ID that Claude uses to replan. The console shows what Claude asked for and what the arm did, every decision, and the gate's live state. Simulation only: the arm, motors and sensors are simulated.

## How we built it

- QNX 8.0 in QEMU: armgate (resource manager, 10 ms tick at FIFO 70), armsim (simulated motor and sensors, brake watchdog at FIFO 72), armwatch (an independent monitor with its own code), aiproxy and paneld (the only network doors), a supervisor. Each runs as its own non-root user with locked abilities; the gate reaches the motor by `devctl` on a file only the gate user can open; state is pushed to readers with `ionotify`.
- The rules are one pure C file, `validate.c`, compiled with qcc for QNX and gcc for tests, fuzzing and replay.
- Host: Python and FastAPI for the Claude planner (tool use, a spending cap, an offline mock), and a web console in TypeScript and three.js.

## Challenges

QEMU on a laptop stalls now and then, which shows up as late ticks. We kept the safety limits and report the stalls honestly instead of loosening the 300 ms watchdog or the tick deadline.

## Accomplishments (measured in QEMU, relative behaviour only)

- 13 of 13 runnable Red Team attacks stopped where expected live, including a note on the cup telling Claude to hurry to your mouth.
- 9,595,547 fuzzed inputs to the gate core, 0 crashes. 2,932 of 2,932 decisions logged on QNX replayed to identical verdicts on Linux.
- Cross-check: in 5 random runs of 100,000 scenarios (1.7 million simulated moves, not exhaustive) the gate accepted no move that armwatch's independent checks would have stopped.
- With illustrative sensor noise on, a frozen sensor still held the arm in about 0.5 s; near the 50 C limit the noisy readings caused false stops, which we measured and left visible rather than tune away.
- The gate's decision log is linked with SHA-256 so an edited record breaks the chain (tamper-evident, not tamper-proof), and the Audit screen replays it.
- The gate at priority 70 kept running under two busy processes at 62; at priority 10 it was starved completely.
- Killing the planner link held the arm in 290 ms; killing the gate braked the motor in 27.3 ms.

## What we learned

A real-time OS gives you the tools (priorities, resource managers, file permissions on devices, message passing) to put a hard line between a clever but untrusted planner and the motor.

## What's next

Real hardware and real sensors, which add noise, delay and drift this simulation leaves out, and a proper safety assessment. Bridle is a prototype, not a certified safety system.

## Built with

qnx, qnx-sdp-8.0, qemu, c, python, fastapi, claude, anthropic-api, typescript, three.js, vite, bun, libfuzzer
