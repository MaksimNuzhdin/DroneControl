#!/usr/bin/env bash
source "$(dirname "$0")/_env.sh"
"$DRONECONTROL_PYTHON" scripts/prepare_dependencies.py --sitl
