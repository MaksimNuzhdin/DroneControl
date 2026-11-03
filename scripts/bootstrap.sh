#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv --system-site-packages .venv || {
    echo 'Install python3-venv with scripts/install_system.sh, then retry.' >&2
    exit 1
  }
fi
export PYTHONNOUSERSITE=1
.venv/bin/python -m ensurepip --upgrade
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/python scripts/prepare_dependencies.py "${@}"
mkdir -p runtime artifacts
printf '%s\n' 'Bootstrap complete. Run scripts/doctor.sh before full simulation.'
