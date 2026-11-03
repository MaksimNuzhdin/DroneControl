#!/usr/bin/env bash
source "$(dirname "$0")/_env.sh"
exec "$DRONECONTROL_PYTHON" -m dronecontrol acceptance "$@"
