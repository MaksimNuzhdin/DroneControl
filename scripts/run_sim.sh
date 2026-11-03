#!/usr/bin/env bash
source "$(dirname "$0")/_env.sh"
exec "$DRONECONTROL_PYTHON" scripts/sim_cli.py start "$@"
