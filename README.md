# DroneControl

A local English-language flight deck and independent MAVLink companion for one ArduCopter vehicle. It embeds the pinned CameraDrone video/recording stack, real Gazebo onboard cameras, exclusive command authority, keyboard flight, verified waypoint missions, visual tasks, telemetry and read-only replay.

The SIM application is implemented and has measured flight, mission, visual-task, fault and stability evidence. Full P0/P1 acceptance remains incomplete until native browser focus/visibility-loss timing is verified. See [current status](STATUS.md), [validation](docs/VALIDATION.md) and the exact profile provenance in the compact evidence summary. No hardware flight is claimed.

![Flight Deck with live onboard Gazebo video](docs/images/flight-deck-gazebo.png)

## Start

Target: Ubuntu 22.04/24.04 x86_64, Python 3.10+, Gazebo Harmonic, OpenGL/EGL rendering and GStreamer. Clone with submodules, then:

```bash
./scripts/install_system.sh
./scripts/bootstrap.sh --simulation
./scripts/doctor.sh
./scripts/run_app.sh
./scripts/run_sim.sh --world field
```

Open [Flight Deck](http://127.0.0.1:8766/). Select the SIM profile and Connect. Startup never arms, takes off, selects hardware or resumes previous authority. The installer adds the official Gazebo apt repository if necessary and requires sudo in your terminal. Prepared local assets support offline operation after initial installation/build.

For installation, flight procedures, missions, visual tasks, recordings, troubleshooting and shutdown, read the **[User Guide](docs/USER_GUIDE.md)**.

## Keyboard

Acquire keyboard control in airborne GUIDED, then hold **Space** to move. Directions are relative to the aircraft:

| Left stick | Action | Right stick | Action |
| --- | --- | --- | --- |
| W | Ascend | ↑ | Forward |
| S | Descend | ↓ | Backward |
| A | Strafe left | ← | Yaw left |
| D | Strafe right | → | Yaw right |

Default limits: 2 m/s horizontal, 1 m/s vertical, 30°/s yaw; diagonals are normalized. Release Space to send zero. Blur, hidden/closed tabs and expired intentions revoke movement through an independent 300 ms server lease. The RC Mode 2 alternative is selectable; layout changes release authority.

## Verify and stop

```bash
./scripts/run_acceptance.sh --suite core
./scripts/run_acceptance.sh --suite rendering
./scripts/stop_sim.sh
./scripts/stop_app.sh
```

Rendering acceptance reports missing scenarios and exits 2 while incomplete. Explicit flight scripts under `tests/sitl/` actually fly the isolated SIM and are separate from unit discovery; see the guide before running them. Only identity-checked owned processes are stopped. Runtime profiles, tokens, recordings, builds and large reports stay outside Git.

An application-only bootstrap (`./scripts/bootstrap.sh`) can run the UI without Gazebo. `./scripts/run_sim.sh --sitl-only` is a separate internal-physics test profile with no onboard video; it is labeled explicitly and does not establish rendered acceptance.

## Documentation

- [User Guide](docs/USER_GUIDE.md)
- [Architecture and process ownership](docs/ARCHITECTURE.md)
- [CameraDrone integration and reproducible patch](docs/CAMERADRONE_INTEGRATION.md)
- [API](docs/API.md) and [OpenAPI](docs/openapi.json)
- [Simulation and coordinate frames](docs/SIMULATION.md)
- [Failsafe matrix](docs/FAILSAFE_MATRIX.md)
- [Validation and results](docs/VALIDATION.md)
- [Remaining acceptance work](docs/STATUS_CHECKLIST.md)
- [Hardware migration](docs/HARDWARE_MIGRATION.md)
- [Third-party notices](THIRD_PARTY.md)

All new application/source/documentation text is English. The original Russian specification is retained unchanged as project input. This implementation is AI-assisted; measured evidence and known limitations are recorded explicitly.
