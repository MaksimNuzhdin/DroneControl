#!/usr/bin/env bash
set -euo pipefail
DRONECONTROL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DRONECONTROL_ROOT"
export PYTHONPATH="$DRONECONTROL_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
export GZ_PARTITION=dronecontrol
export GZ_IP=127.0.0.1
export GZ_TRANSPORT_RCVHWM=2
export GZ_TRANSPORT_SNDHWM=2
# Keep unrelated user packages (notably protobuf) out of the Gazebo runtime.
export PYTHONNOUSERSITE=1
DRONECONTROL_PYTHON="$DRONECONTROL_ROOT/.venv/bin/python"
if [[ ! -x "$DRONECONTROL_PYTHON" ]]; then
  echo 'Run ./scripts/bootstrap.sh first.' >&2
  exit 1
fi
