# Architecture

DroneControl uses two local processes. The ground server owns the browser UI and the CameraDrone source manager. The companion owns the sole application MAVLink connection, a 20 Hz flight loop, command authority, tasks and session events. Killing the browser or ground process does not remove the companion watchdog. Killing the companion requires an autopilot/external failsafe; a dead process cannot send HOLD.

```mermaid
flowchart LR
    Browser <-->|REST and unique JPEG preview| Ground
    Ground -->|Private requests and calibrated frames| Companion
    Companion <-->|MAVLink commands and telemetry| FC[ArduCopter]
    Gazebo -->|Native onboard camera images| Ground
    Gazebo <-->|JSON physics| FC
    RC[Independent virtual receiver] -->|Receiver overrides| FC
```

Ground-truth pose/contact subscriptions belong only to explicit test evaluators. They are absent from the image estimator and flight controller path.

| Boundary | Responsibility | Transport |
| --- | --- | --- |
| Ground / `127.0.0.1:8766` | UI, camera source, media, local simulation controls | Browser REST, SSE, MJPEG |
| Companion / `127.0.0.1:8767` | MAVLink, leases, command/mission state, image-only estimation, flight journal | Private HTTP with a generated process token |
| CameraDrone local engine / random loopback port | One source owner, transforms, preview, analysis, recorder, input library and presets | Authenticated upstream camera API |
| ArduCopter / UDP destination `14550` | Actual flight controller, physics when internal SITL is explicitly selected | MAVLink 2; expected sysid/compid `1/1` |
| Virtual RC / UDP destination `14551` | Separate receiver path, neutral sticks and mode channel for takeover tests | MAVLink override, sysid/compid `255/192`, no GCS heartbeat |
| Gazebo / partition `dronecontrol` | Physical world and onboard image sensors | Native Gazebo transport 13 / messages 10 |

Port 8765 is reserved for an existing independent CameraDrone installation. DroneControl neither stops nor changes it. The application uses system/component `255/191`; only the companion sends its GCS heartbeat. Additional GCS software can change failsafe conditions and is excluded from the baseline test profile.

## Authority and commands

The companion thread serializes requests through a bounded queue. A single lease contains an owner, unguessable token, generation, increasing sequence and 300 ms TTL. Expiry destroys authority; a late renewal cannot revive it. Public telemetry excludes lease tokens. Keyboard intentions have an independent age limit even when a lease is renewed. Browser blur, visibility loss and key release complement the backend watchdog. A second browser cannot acquire the same vehicle.

HTTP requests never run a flight control loop. Commands receive stable IDs, separate from task IDs. Critical submissions require request IDs; retries with the same body return the same command/task and do not reissue motion. Request IDs are kept in a bounded process-local cache; they are not restored after a crash. There is no automatic reconnection, arming, takeoff or task resume.

`COMMAND_ACK` acceptance and observed completion are separate states. Rejection and deadline expiry remain visible. Velocity setpoints do not have an ACK; they are monitored through heartbeat, mode, telemetry and age gates. A mode change to a pilot mode revokes control and never automatically switches back. Safety HOLD sends a zero intention and requests BRAKE with healthy navigation. Navigation failure stops application intentions and defers the flight response to the configured FC failsafe rather than assuming RTL is universally valid.

Mission upload implements item requests, a bounded exchange deadline, ACK checks, and complete count/item readback. Execution completion additionally requires observed waypoint progress and landed/disarmed state. Mission upload is restricted to disarmed operation. The SIM file limits waypoint speed to 2 m/s. User mission points use local world ENU and relative-home altitude; MAVLink mission items use integer global coordinates and relative-home altitude.

## Images and time

Gazebo has one latest-only image slot. The adapter subscribes to front/down cameras but publishes only the selected source. It never falls back to synthetic frames. Missing data does not refresh the frame timestamp. The upstream camera API attaches metadata belonging to the encoded preview JPEG, preventing newer capture timestamps from being attributed to older previews.

Each external frame identifies its source epoch, frame ID, camera, simulation capture time and host monotonic receive time. The companion validates the host-monotonic age and rejects duplicate frames. Simulation capture and process receive clocks are not subtracted to claim end-to-end latency. Source FPS and preview FPS are separate. Simulation rewind, geometry changes and camera changes invalidate tracking/history and require explicit renewed flight authority.

Marker estimation reads image pixels, intrinsics, distortion and camera extrinsics. It has no simulation imports and no access to world target poses. It reports reprojection residual and a simple range uncertainty estimate, not a calibrated identity probability. CameraDrone's original template tracker remains available for manually selected ROI overlays. Metric follow uses a known-size fiducial identity; it does not pretend the fixed-size template tracker measures target distance.

## Persistence and replay

Versioned profiles, private camera configuration and the companion token live under `runtime/`. Flight JSONL events include monotonic and UTC wall timestamps, telemetry, command ACKs and authority/task transitions. The bounded event queue and background disk writer are independent of the flight loop. Per-session and total journal limits stop recording without deleting user data. Camera media reuse CameraDrone's bounded recorder and metadata sidecars.

Replay endpoints read stored events and have no path to MAVLink submission. The browser disables motion during replay and never reissues recorded commands. Diagnostic JSON includes only project configuration, state, dependency revisions and recent events; it excludes camera/companion tokens and video.

## Decisions and limits

- Flask and vanilla JavaScript preserve the established CameraDrone architecture and avoid an unnecessary frontend build chain.
- Gazebo Harmonic and ArduCopter 4.6.3 are pinned dependencies exercised by actual rendered flight and mission trials; acceptance results remain separate.
- Native Gazebo Python transport preserves sensor timestamps without requiring ROS 2 or a second video stack.
- Hardware camera controls remain in CameraDrone. A hardware camera token must be installed privately; no token is part of a profile export.
- Precision landing is experimental and SIM-only. Each connection requires explicit reviewed PLND readback and fresh calibrated down-camera observations; repeatability/loss acceptance is tracked separately.

## Commissioned SIM landing and fault evaluation

SIM precision landing is opt-in. A bounded read-only parameter exchange verifies the reviewed FC PLND settings while disarmed. It does not reconfigure hardware or silently commission on startup. Fresh down-camera PnP observations are sent as MAVLink BODY_FRD LANDING_TARGET messages once per frame; FC LAND owns descent. Above the final boundary, sustained observation loss revokes the task and requests BRAKE when navigation permits. A centered final descent below 2 m uses a fresh FC downward range sensor. Reset/reconnect invalidates commissioning.

The FC sensor-fault adapter only writes a fixed set of SIM parameters, retains observed originals and verifies writes/restoration by readback. MAVLink blackout, journal ENOSPC and recorder failure are isolated SIM controls. None is available on HW. Native contact/model pose subscriptions live in explicit test evaluators, never in the controller. The scenario target driver reads an evaluator-only trajectory file; image-based flight has no access to that file or truth log.

The Flight Deck uses one pending JPEG request with a timeout, unique frame identities and decoded-image replacement. Displayed preview FPS and local preview receipt age are distinct from source FPS/capture time. Camera Studio retains its original MJPEG interface. Recording errors remain visible without turning a live camera source into a failed capture source.
