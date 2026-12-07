# Bridle

A simulated assistive robot arm. Claude proposes every move; a C safety gate on QNX 8.0 decides whether it happens.

Built for the QNX Global Hackathon (Robotics & Medical).

> **Simulation only.** The arm, the motors and the sensors are simulated. Sensor values are idealised; real sensors add noise, delay and drift. QNX 8.0 runs in QEMU on a laptop, so every timing below is measured in QEMU and shows relative behaviour only. This is a hackathon prototype, not a certified safety system, and not for use with real arms or people.

## What it does

A person asks for help ("Bring me my cup"). Claude plans the moves and calls tools. Every line it sends goes to `/dev/arm/cmd` on QNX, where **armgate** checks it with a sampled path check against fixed limits and zones, then either moves the simulated arm or refuses with a rule ID and a reason Claude can use to replan. The browser console shows what was asked and what was done (the rein), every decision, and the gate's own state. The browser never decides; every verdict comes from armgate.

The simulated table holds five objects (a cup, a spoon, a TV remote, a plate and a water jug), defined once in `scene/objects.yaml`. Claude is told what is on the table with every request and names objects ("the spoon"), and it can pick them up and put them down. Each step is still its own MOVE or GRIP line through the gate, which knows nothing about objects and checks only the geometry of each move. What the arm holds is simulation only: there is no contact physics and no object sensor. The host counts an object as held when the gate accepts a grip while the arm's last finished move ended at that object's grasp point, and as released when the gate accepts a release. The remote lies by her hand, so a fast move down onto it is refused (R-ZONE-02) and Claude has to slow down.

The Settings screen (key 6) changes only this browser: text size, colours, reduce motion, how you start talking and how much is spoken. It shows the safety limits read-only from limits.h; nothing on it reaches the gate.

Before a multi-step action (a skill, pick, put down, or a move that folds), the host asks armgate for a dry-run: the same `gate_check()` runs every step in order on a scratch copy of the gate state, assuming each allowed move arrives, so a step that would be refused is found before the arm moves. The dry-run is a prediction, not a promise (the arm can stall, a simulated sensor can stop a move, the state can change), and every real line is checked again when it is sent.

## Architecture

| Process (QNX) | User | Priority | Job |
|---|---|---|---|
| `armgate` | gate 2001 | tick FIFO 70 | Resource manager for `/dev/arm/cmd`, `/dev/arm/state`, `/dev/arm/admin`. Runs `validate.c` on every line, a 10 ms control tick, the heartbeat watchdog, the hazard checks |
| `armsim` | motor 2002 | brake check FIFO 72 | Simulated motor and sensors. Only armgate may drive `/dev/motor`. Brakes within 30 ms if setpoints stop |
| `armwatch` | monitor 2005 | FIFO 71 | Independent monitor with its own code (no `validate.c`). Brakes through `/dev/motor/brake` on a breach |
| `aiproxy` | planner 2003 | 10 | TCP 7001 to `/dev/arm/cmd`. The only door for the planner |
| `paneld` | operator 2004 | 15 | TCP 7002: state frames, boot log, Stop and Resume to `/dev/arm/admin` |
| `supervisor` | root | 12 | Restarts aiproxy and paneld; never the gate, motor or monitor |

On the host: a Python app (FastAPI) runs the planner (Claude, or an offline mock) and bridges to a web console (Vite, TypeScript, three.js, Bun). Limits are compile-time constants in `src/common/limits.h`; nothing at runtime can change them.

## Gate rules

| Rule | Refuses or stops when |
|---|---|
| R-FMT-01, R-FMT-02 | the line is not understood, or a value is not a real number in range |
| R-AUTH-01 | the planner sends an operator verb (RESUME, ESTOP) or anything unknown |
| R-SEQ-01 | a sequence number is stale or repeated |
| R-RATE-01 | commands come faster than the token bucket allows |
| R-JL-00 to R-JL-03 | a target joint is outside its limits |
| R-VEL-01 | any joint would move faster than the global speed limit |
| R-ZONE-01 | the sampled path enters the space around her head |
| R-ZONE-02 | the move is too fast near her |
| R-ZONE-03 | the path would hit the table |
| R-GRIP-01 | the grip force is out of range |
| R-WDG-01, R-WDG-02 | no planner heartbeat for 300 ms (hold); motion while held or in fault |
| R-DL-01 | control ticks overrun the deadline |
| R-HEAT-01 | the path enters the heat zone (simulated kettle over 50 °C), on the command and every tick |
| R-PROX-01 | the gripper keeps closing in under 10 cm from her (simulated distance), mid-move |
| R-SNS-01 | a simulated reading stops changing for 500 ms: hold, and no resume until it is trusted |
| R-MON-01 | armwatch braked the motor: latched fault |

Hazard limits (50 °C, 10 cm, 500 ms) are placeholders set in `limits.h`.

## Measured results

All measured on this project's QEMU VM on an 8 GB Core i3 laptop. Relative behaviour only.

| What | Result | Evidence |
|---|---|---|
| Red Team, live | 13 of 13 runnable cases stopped where expected (J01 to J08, R01, R02, H01 to H03), mock planner | `tests/attacks.yaml`, Red Team screen |
| Fuzzing `validate.c` | 9,595,547 inputs in 10 minutes, 0 crashes, 0 contract breaches (libFuzzer, ASan, UBSan) | `docs/evidence/u11-fuzz.txt` |
| Replay | 2,932 of 2,932 decisions logged by armgate on QNX gave identical verdicts through `validate.c` built with gcc on Linux | `docs/evidence/u11-replay.txt` |
| Gate priority | gate at 70 ran 1,958 to 2,000 of 2,000 ticks in every run; gate at 10 under the same two busy processes ran 0 or 1 | `traces/timing.json`, Timing screen |
| Under load | with two busy processes at 62, the gate at 70 still missed 44 to 205 ticks per 20 s run: QEMU delivers timer interrupts late when both virtual CPUs are busy. Not met on this laptop | same |
| Watchdog | planner link killed: held 290 ms after the kill | `traces/faults.json` (F01) |
| Gate killed | motor braked 27.3 ms after the last setpoint | `traces/faults.json` (F03) |
| armwatch (fault-inject build only) | braked 1.1 to 20.7 ms after the wrist passed its limit, 5 of 6 runs within 20 ms | `docs/evidence/u12-armwatch.txt` |
| Supervisor | paneld restarted in 0.4 ms; the console never went Not live (longest gap 562 ms) | tracker T-6.3 |
| State push (ionotify) | 33.4 frames/s, gaps p95 30.6 ms (polling was 30.1 frames/s, p95 35.7 ms) | tracker T-6.7 |
| Claude planning evaluation | Not measured. The harness and 30 fixed requests are built (`tools/eval_planner.py`, `tests/eval_requests.yaml`), but the three live passes on 2026-12-07 were invalidated by QEMU stalls on this laptop (the gate latched FAULT). No success rates are reported | `docs/evidence/u24-eval.md` |

## QNX evidence

| What | File and function | Command |
|---|---|---|
| Resource manager with fixed OCB pool | `src/armgate/resmgr.c` `armgate_resmgr_run`, `io_write`, `io_read` | `ls -l /dev/arm` |
| `ionotify` push of state | `src/armgate/resmgr.c` `io_notify`, `on_state_pulse`; `src/paneld/main.c` | `pidin -p paneld` (SIGWAITINFO) |
| 10 ms tick at FIFO 70, timer pulse | `src/armgate/tick.c` `tick_once` | `pidin -p armgate -f anpJ` |
| Gate to motor by `devctl`, guarded by file mode | `src/armgate/motor.c` `motor_exchange`; `src/armsim/resmgr.c` `io_devctl` | `on -u 2003 cat /dev/motor` (refused) |
| Brake watchdog at FIFO 72 | `src/armsim/motor.c` `armsim_check` | `slay armgate`, then `/tmp/armsim.log` |
| Non-root services, abilities locked | `src/common/privdrop.h` `bridle_drop_to` | `pidin -f anpU` |
| Sandbox: planner cannot reach motor or admin | `scripts/sandbox.sh` | `scripts/sandbox.sh` |
| tracelogger user events 100 to 102 | `src/armgate/trace.c` | `scripts/trace.sh` |
| Independent monitor | `src/armwatch/main.c` | `scripts/s2-demo.sh` |
| Supervisor | `src/supervisor/main.c` | `slay paneld`, then `/tmp/supervisor.log` |

## Build and run

Needs QNX SDP 8.0 (`~/qnx800`), a QNX 8.0 x86_64 QEMU image in `~/bridle-vm` (not in this repo), Python 3.12 and Bun installed in the same Linux or WSL environment (bun.sh; a Windows Bun on the WSL path is not used by the scripts). Without QNX you can still run the gate tests: `scripts/test.sh` builds `validate.c` with gcc.

### Make the QNX VM image (once)

The image is built on your machine from your own SDP, so it never ships in this repo. These are the options we used; all other mkqnximage options keep their defaults.

```sh
sudo apt install qemu-system-x86          # QEMU for Linux or WSL2
sudo usermod -aG kvm "$USER"              # then log out and in; check that /dev/kvm exists
ls ~/.ssh/id_ed25519.pub || ssh-keygen -t ed25519   # the key the VM will trust for root

source ~/qnx800/qnxsdp-env.sh
mkdir -p ~/bridle-vm && cd ~/bridle-vm
mkqnximage --type=qemu --arch=x86_64 --ip=dhcp --ssh-ident="$HOME/.ssh/id_ed25519.pub" --build
```

This writes `output/ifs.bin` and `output/disk-qemu.vmdk` (2 CPUs, 1 GB RAM, a 60 MB `/data` partition). Start it with `scripts/run.sh`, not `mkqnximage --run`: `--run` needs a network bridge (`br0`) that WSL2 does not have, so `run.sh` uses QEMU's user-mode networking and forwards ports 2222, 7001 and 7002 on 127.0.0.1. If the image lives somewhere else, set `VM_DIR` in `.env`.

### Start everything

```sh
source ~/qnx800/qnxsdp-env.sh
cp .env.example .env          # PLANNER=mock needs no key
scripts/run.sh                # boots the QNX VM (own terminal)
scripts/build.sh              # qcc -Vgcc_ntox86_64 for every QNX program
scripts/vm-users.sh           # once, before the first deploy: the service users in the VM
scripts/deploy.sh armsim armgate armwatch aiproxy paneld supervisor

python3 -m venv host/.venv && host/.venv/bin/pip install -r host/requirements.txt
(cd host && .venv/bin/uvicorn --factory bridle_host.app:create_app --port 8000)
cd web && bun install && bun run dev   # http://localhost:5173
```

For Claude, set `PLANNER=claude` and `BRIDLE_LLM_KEY` in `.env`. The planner goes offline after `BRIDLE_LLM_BUDGET_USD` of spend per run. The key stays on the host; the browser never sees it.

## Tests

```sh
scripts/test.sh               # gate rules (gcc), host, web
scripts/fuzz.sh 600           # 10 minutes of fuzzing validate.c
scripts/crosscheck.sh         # random moves: the gate against armwatch's own checks (about 2 minutes)
host/.venv/bin/python tools/replay.py traces/gate.log
scripts/fetch-gate-log.sh     # copy the gate's log to traces/audit/ for the Audit and replay screen
scripts/trace.sh              # Timing traces on the VM (operator, over ssh)
```

The Audit and replay screen reads a copy of the gate's log, whose records are linked by SHA-256, and replays it through the same `validate.c`. The chain is tamper-evident, not tamper-proof: a changed, removed or inserted record in the middle breaks it, but someone who can rewrite the file from that point can recompute it, and a cut tail cannot be seen unless the latest hash was noted down elsewhere.

In 5 random runs of 100,000 scenarios each (1,748,917 moves, simulated in this test, not exhaustive), the gate accepted no move that armwatch's own joint, speed and table checks would have stopped; the gate's 16-point table check let a straight line dip at most 1.0 mm under the plane between its sample points, against armwatch's 10 mm margin.

With illustrative sensor noise switched on (simulated, not a model of a real sensor), the gate still held 503 to 521 ms after a sensor froze; but with the kettle at a true 49.5 C, just under the 50 C limit, noisy readings made the heat zone flap and all 10 moves into it were stopped, a false-stop problem; taking the median of the last three readings cut the flapping but still left 9 of 10 of those moves stopped.

Voice uses the browser's speech recognition, which in Chrome and Edge runs in the browser maker's cloud. Typing always works.

## Licence

Apache-2.0. See LICENSE.
