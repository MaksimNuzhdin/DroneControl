#!/usr/bin/env bash
# Explicit system-package installation, separate from ordinary bootstrap and startup.
set -euo pipefail
. /etc/os-release
if [[ "${ID}" != ubuntu || ( "${VERSION_ID}" != 22.04 && "${VERSION_ID}" != 24.04 ) ]]; then
  echo 'Supported target: Ubuntu 22.04 or 24.04 x86_64.' >&2
  exit 1
fi
sudo apt-get update
sudo apt-get install -y python3-venv python3-dev build-essential cmake git pkg-config curl gnupg lsb-release \
  gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad \
  gstreamer1.0-plugins-ugly gstreamer1.0-libav libopencv-dev rapidjson-dev libgstreamer1.0-dev \
  libgstreamer-plugins-base1.0-dev mesa-utils libegl1-mesa-dev
# Follow the official OSRF repository installation if Gazebo packages are unavailable.
if ! apt-cache show gz-harmonic >/dev/null 2>&1; then
  echo 'Add the official Gazebo stable apt repository first:' >&2
  echo 'https://gazebosim.org/docs/harmonic/install_ubuntu/' >&2
  echo 'Then install: gz-harmonic libgz-sim8-dev python3-gz-transport13 python3-gz-msgs10' >&2
  exit 2
fi
sudo apt-get install -y gz-harmonic libgz-sim8-dev python3-gz-transport13 python3-gz-msgs10
