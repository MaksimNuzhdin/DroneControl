#!/usr/bin/env bash
set -euo pipefail
DRONECONTROL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DRONECONTROL_ROOT"
export PYTHONPATH="$DRONECONTROL_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
export GZ_PARTITION=dronecontrol
DRONECONTROL_PYTHON="$DRONECONTROL_ROOT/.venv/bin/python"
if [[ ! -x "$DRONECONTROL_PYTHON" ]]; then
  echo 'Run ./scripts/bootstrap.sh first.' >&2
  exit 1
fi
