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
# Official instructions: https://gazebosim.org/docs/harmonic/install_ubuntu/
if ! apt-cache show gz-harmonic >/dev/null 2>&1; then
  echo 'Adding the official Gazebo stable apt repository.'
  gazebo_repo_tmp=$(mktemp -d)
  trap 'rm -rf -- "$gazebo_repo_tmp"' EXIT
  curl --fail --show-error --silent --location \
    https://packages.osrfoundation.org/gazebo.gpg \
    --output "$gazebo_repo_tmp/gazebo.gpg"
  gpg --no-options --homedir "$gazebo_repo_tmp" --batch --show-keys \
    "$gazebo_repo_tmp/gazebo.gpg" >/dev/null
  sudo install -m 0644 "$gazebo_repo_tmp/gazebo.gpg" \
    /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg
  printf 'deb [arch=%s signed-by=/usr/share/keyrings/pkgs-osrf-archive-keyring.gpg] https://packages.osrfoundation.org/gazebo/ubuntu-stable %s main\n' \
    "$(dpkg --print-architecture)" "$VERSION_CODENAME" \
    > "$gazebo_repo_tmp/gazebo-stable.list"
  sudo install -m 0644 "$gazebo_repo_tmp/gazebo-stable.list" \
    /etc/apt/sources.list.d/gazebo-stable.list
  sudo apt-get update
fi
sudo apt-get install -y gz-harmonic libgz-sim8-dev python3-gz-transport13 python3-gz-msgs10
