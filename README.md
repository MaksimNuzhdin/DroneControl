# DroneControl

A local English-language ground station and independent companion for one ArduCopter vehicle. It embeds the pinned CameraDrone camera/recording stack and supplies a native Gazebo image adapter, explicit command authority, missions, telemetry and session replay.

**Status:** executable foundation with real SITL testing; full rendered P0/P1 acceptance is incomplete. Camera absence is displayed honestly. See [STATUS.md](STATUS.md) and [validation](docs/VALIDATION.md). Precision-landing flight is currently inhibited pending commissioning and acceptance. No real flight is claimed.

## Quick start

Target: Ubuntu 22.04/24.04 x86_64, Python 3.10+, Gazebo Harmonic, OpenGL/EGL-capable rendering, GStreamer x264/MP4 plugins. System installation is an explicit separate operation:

```bash
./scripts/install_system.sh
./scripts/bootstrap.sh --simulation
./scripts/doctor.sh
./scripts/run_app.sh
./scripts/run_sim.sh --world field
```

Open **http://127.0.0.1:8766/**. The existing independent CameraDrone service on port 8765 is preserved. Ground and companion use ports 8766 and 8767; application telemetry and independent virtual RC use UDP destinations 14550 and 14551. Startup never arms, takes off, selects hardware automatically or resumes a task.

If the Gazebo apt repository is not configured, `install_system.sh` stops with the official installation link and exact package names. It does not change networking, firewall, SSH or radio settings. The initial installation needs network access. Prepared local models, UI assets and worlds do not depend on Fuel, map tiles, cloud services or frontend CDNs.

To run the application without installing rendering dependencies:

```bash
./scripts/bootstrap.sh
./scripts/run_app.sh
```

The UI is available, but the default Gazebo camera remains **unavailable**. For a genuine non-rendering autopilot test, build the pinned ArduCopter with `scripts/build_sitl.sh`, then run:

```bash
./scripts/run_sim.sh --world field --sitl-only
```

This explicit internal-physics profile provides real MAVLink flight behavior and **no rendered onboard camera**. It does not satisfy Gazebo acceptance. The UI must not be confused with a completed flight simulator.

## Flight workflow

1. Select the explicit SIM profile and Connect. Wait for fresh position, healthy GPS/EKF and observed FC state.
2. Select GUIDED, then Arm motors. Confirm each action and wait for its observed result. Arming failures remain visible with FC status text; checks are never disabled to force progress.
3. Confirm Take off to the configured relative-home altitude.
4. Acquire keyboard control explicitly. Hold **Space** while moving.
5. Use HOLD, Land here, or Return & land. Disarm is only accepted after ON_GROUND is observed.

The default keyboard layout implements the requested two sticks:

| Left stick | Action | Right stick | Action |
| --- | --- | --- | --- |
| W | Ascend | ↑ | Forward |
| S | Descend | ↓ | Backward |
| A | Move left | ← | Yaw left |
| D | Move right | → | Yaw right |

The movement frame is **body FRD**. ArduPilot manages the actual bank/pitch necessary for commanded velocity. Default limits are 2 m/s horizontal, 1 m/s vertical and 30°/s yaw; diagonals are normalized. Releasing Space sends zero. Blur, a hidden/closed tab, expired intentions or the 300 ms backend lease revoke movement. The RC Mode 2 layout is also selectable; switching layouts releases the old lease and requires explicit reacquisition.

For missions, click the offline ENU map to place waypoints, upload while disarmed, wait for complete readback verification, then arm and start the verified mission. The generated mission includes takeoff and a final RTL. Pause/cancel request a navigation-valid HOLD and never restore old authority automatically.

The original CameraDrone source controls, presets, snapshots, finalized MP4, local media and synthetic/replay laboratory are available through **Camera Studio**. Synthetic and replay sources are labeled; they do not become Gazebo acceptance. Metric follow requires a fresh calibrated front-camera fiducial pose; selecting an ROI only starts the overlay, not flight.

## Stop and verify

```bash
./scripts/stop_sim.sh
./scripts/stop_app.sh
./scripts/run_acceptance.sh --suite core
./scripts/run_acceptance.sh --suite rendering
```

Stop affects only recorded process groups whose PID/start identity still matches the launched process. No global kill commands are used. `--suite rendering` currently exits 2 and records missing rendered evidence; it does not manufacture PASS results.

The explicit simulated-flight test is separate from unit discovery:

```bash
# Start SITL and connect the SIM profile first. Requires the vehicle disarmed.
.venv/bin/python tests/sitl/flight_check.py
```

This command actually arms and flies the isolated local SITL. It refuses other application URLs/environments and does not run against hardware. Its local report distinguishes internal physics from A02. Additional real mission and receiver tests are documented in [validation](docs/VALIDATION.md).

## Project documentation

- [Architecture and process ownership](docs/ARCHITECTURE.md)
- [CameraDrone reuse, pinned SHA and patch](docs/CAMERADRONE_INTEGRATION.md)
- [API and schemas](docs/API.md), [OpenAPI](docs/openapi.json)
- [Failsafe matrix](docs/FAILSAFE_MATRIX.md)
- [Simulation, sources and coordinate frames](docs/SIMULATION.md)
- [Hardware migration](docs/HARDWARE_MIGRATION.md)
- [Validation and remaining acceptance](docs/VALIDATION.md)
- [Third-party notices](THIRD_PARTY.md)

Runtime profiles, secrets, media, logs, SITL builds and large reports are excluded from Git. Private tokens are never exported to the browser. This implementation was AI-assisted; review and acceptance evidence are retained explicitly.
