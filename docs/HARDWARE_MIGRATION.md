# Hardware migration

No real flight controller, physical receiver or Raspberry Pi is automatically connected by startup. The hardware template is deliberately incomplete and must be explicitly selected and confirmed. SIM parameters are never applied to HW.

## Flight controller transport

Create a new version-1 profile from `configs/hardware.template.json`. Select a stable `/dev/serial/by-id/...` path and the baud rate configured on the FC telemetry port, or an explicit private UDP endpoint. Match vehicle system/component IDs; give the application a distinct system ID and documented GCS component. The implementation supports UDP, TCP and pymavlink serial. The serial contract is tested through a local pseudoterminal, not through a real UART.

Verify board-specific UART voltage levels, power requirements, grounds and connector documentation. Do not connect RS-232 signaling to a TTL UART or infer pinout from a generic board family. The project intentionally contains no guessed pinout for an unknown FC/Pi revision.

Document telemetry rates, heartbeat ownership, other GCS software and FC GCS/GUIDED/RC/battery/fence settings before bench testing. Physical RC connects directly to the FC; the companion is not its required intermediary. Configure a dedicated mode switch and verify that the FC actually changes to the pilot's mode and stops accepting task setpoints. Stick priority differs by FC mode and is not universally automatic.

## Camera and companion

The CameraDrone Pi backend remains the single owner of Picamera2/libcamera and its encoder. Install the actual private camera token in `runtime/ground/camera-private.json` with mode 0600, or provision an equivalent private runtime file. The profile may contain a plain private camera endpoint but never its token. Do not put credentials in browser JavaScript, URLs, profile exports or diagnostic bundles.

Use the existing CameraDrone host controls to verify snapshot, recording, metadata, reconnect and sensor capabilities. The virtual camera's exposure, focus and HDR do not establish physical sensor behavior. No second sensor owner or independent encoder is started by DroneControl.

Measure intrinsics, distortion, lens/FOV, crop/rotation and camera-to-body extrinsics for the actual assembly. Changes to geometry invalidate ROI/calibration and stop visual flight. The initial hardware JPEG path has no verified exposure-clock mapping, so metric follow remains blocked until timestamps and geometry are validated. Do not claim end-to-end latency from HTTP round-trip or decoded-frame intervals.

The companion is a separate process and its domain/control code does not import Gazebo. Move that process to the Pi only after measuring CPU/RSS, source/preview/inference rates, analysis age, dropped frames and temperature on the exact Pi model. Front/down virtual sensors and ideal simulated measurements are not promises that the physical aircraft already has them. Required sensors or valid calibration missing on HW must inhibit the corresponding task.

## Bench-to-flight sequence

1. With propellers removed, verify identities, actual mode/armed/landed feedback, bounded command timeout, rejection/pre-arm reporting, camera ownership and clean recorder shutdown.
2. Test physical RC takeover and receiver loss directly at the FC. Separately test companion loss, ground loss, navigation faults and battery policy. Do not rely on a process to send HOLD after it has died.
3. Validate power, cooling, storage space, cable retention and reconnect behavior. A restarted companion restores display/configuration, not authority, arming or an old task.
4. Calibrate and commission known-size visual tracking and precision landing separately. Real rangefinder validity and camera pose must replace the simulated profile assumptions. Verify PLND loss/abort behavior on the selected FC firmware.
5. Any later propeller-on or flight tests are separate user-controlled work. Simulator results do not establish real-flight safety, sensor accuracy or Pi performance.

The current implementation's hardware status is **NOT RUN**. Local serial and HTTP contract tests do not change that status.
