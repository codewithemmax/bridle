# Bridle

A simulated assistive robot arm. Claude proposes every move; a C safety gate on QNX 8.0 decides whether it happens.

Built for the QNX Global Hackathon (Robotics & Medical).

## Honest scope

- Everything is simulated: the arm, the motors and the sensors.
- QNX 8.0 runs in QEMU on a laptop. Timings are measured in QEMU, relative behaviour only.
- The gate uses a sampled path check against fixed zones. It is a hackathon prototype, not for use with real arms or people.
- The browser never decides. Every verdict comes from armgate on QNX.

## Layout

| Path | What |
|---|---|
| `src/` | C for QNX: armgate, armsim, aiproxy, paneld |
| `tests/` | attacks.yaml and pytest rule tests |
| `host/` | Python host app (planner, bridge) |
| `web/` | Web console (Vite, TypeScript, three.js, Bun) |
| `scripts/` | run, build, deploy, test |
| `docs/` | design documents and boards |

## Quick start

```sh
source ~/qnx800/qnxsdp-env.sh
cp .env.example .env      # fill in if you use PLANNER=claude
scripts/run.sh            # boots the QNX VM (own terminal)
scripts/build.sh          # builds C for QNX with qcc
scripts/deploy.sh armgate # slay, scp, start in the VM
scripts/test.sh           # host tests
```

## Rules

The rule table is added as the rules are built.

## Licence

Apache-2.0. See LICENSE.
