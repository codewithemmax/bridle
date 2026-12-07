#!/usr/bin/env bash
# Live checks of the illustrative sensor noise (U-23, D-77). Operator tooling: switches the noise
# over ssh as root (/dev/simnoise), runs tools/noise_demo.py against the VM, and switches back to
# IDEAL at the end. Needs the VM and the stack deployed with the U-23 armsim, and no host app on
# port 8000 using the same links. Simulation only; the noise is illustrative.
# usage: scripts/noise-demo.sh [--checks 123] [--healthy-s 360] [--n-prox 20] [--n-kettle 10]
set -euo pipefail
. "$(dirname "$0")/env.sh"
cd "$BRIDLE_ROOT"
host/.venv/bin/python tools/noise_demo.py "$@"
