# DroneControl user guide

DroneControl is a local flight deck for a single ArduCopter vehicle. The ground application manages video and the interface; an independent companion process owns MAVLink flight commands and the control watchdog. The interface, API and project documentation use English.

Start with simulation. Current measured results and unfinished acceptance work are listed in [validation](VALIDATION.md) and [project status](../STATUS.md). Hardware commissioning is a separate activity, described in [hardware migration](HARDWARE_MIGRATION.md). A successful software test does not establish real-aircraft readiness.

![Flight Deck during image-based follow in Gazebo](images/flight-deck-gazebo.png)

## Install and start

Supported development target: Ubuntu 22.04 or 24.04 x86_64, Python 3.10+, Gazebo Harmonic, GStreamer and an OpenGL/EGL-capable GPU. The measured reference host is documented in validation. For a fresh checkout:

```bash
git clone --recurse-submodules https://github.com/MaksimNuzhdin/DroneControl.git
cd DroneControl
./scripts/install_system.sh
./scripts/bootstrap.sh --simulation
./scripts/doctor.sh
./scripts/run_app.sh
./scripts/run_sim.sh --world field
```

The system installer requires your sudo password in your terminal. It adds the official Gazebo stable apt repository when needed. Bootstrap downloads pinned dependencies and builds SITL and the Gazebo plugin. Subsequent starts use prepared local assets without Internet access. Bootstrap excludes unrelated Python user packages so their protobuf versions cannot override Gazebo's system bindings.

Open [Flight Deck](http://127.0.0.1:8766/) on the same computer. A separate CameraDrone service on port 8765 can continue running. Ground uses TCP 8766, the private companion uses TCP 8767, and the simulated FC sends to UDP 14550; an independent virtual receiver uses UDP 14551. Default services listen locally. Starting the application does not arm motors, take off or resume a previous task.

Start the application before the simulator. In the Connection profile panel, select **SIM · Local SITL / Gazebo** and click **Connect**. Wait for fresh telemetry, GPS fix and **NAV READY**. Cold-start IMU/GPS/EKF calibration can take tens of seconds. If arming is rejected, read the FC message in Event Log and wait for calibration or resolve the reported condition. Do not disable arming checks.

`doctor.sh` reports package imports, the plugin, renderer and ports separately. Ports occupied by your already-running DroneControl processes are expected; stop those processes before using the port-availability result as a clean-start check. Device presence alone is not rendering validation.

## Read the flight deck

The top row shows MAVLink freshness, camera freshness, companion loop rate, control authority, the observed FC mode and arm/landed state. An accepted request is not necessarily a completed action: commands progress through pending, accepted and observed states, or report a rejection/timeout.

The camera panel shows the active **FRONT** or **DOWN** camera, source and preview FPS, frame identity and age. **NO SIGNAL** means no frame has arrived; **STALE VIDEO** means the latest frame is too old. Unavailable cameras do not silently become synthetic images. The simulation panel reports the world, seed and measured real-time factor (RTF). RTF near 1 means simulated time tracks wall time.

The map is an offline local ENU map: east is right and north is up. Altitudes in operator commands and mission points are relative to the FC home. The aircraft trail uses observed navigation. The event log reports FC status text, commands, authority changes and tasks.

## Take off and land

1. Select **GUIDED**, confirm the SIM action, and wait for the observed mode.
2. Select **Arm motors**, confirm, and wait for **ARMED**.
3. Set **Takeoff altitude** in meters relative to home, select **Take off**, and wait for the requested height.
4. For a stationary hold, select **HOLD**. With healthy navigation this requests FC BRAKE; motors remain armed.
5. **Land here** requests descent at the current location. **Return & land** requests RTL, which returns home before landing.
6. Wait for **LANDED / DISARMED**. Manual disarm is accepted only with observed ON_GROUND.

Default task limits are a 100 m radius, 5–20 m task altitude, 2 m/s horizontal velocity, 1 m/s vertical velocity and 30 degrees/s yaw. Horizontal diagonals are normalized. A commanded task boundary is not a replacement for the FC fence or failsafes.

## Fly with the keyboard

After taking off in GUIDED, select **Acquire keyboard control** and confirm. Hold **Space** while pressing movement keys. The default two-stick layout is:

| Left stick | Action | Right stick | Action |
| --- | --- | --- | --- |
| W | Ascend | Up arrow | Forward |
| S | Descend | Down arrow | Backward |
| A | Strafe left | Left arrow | Yaw left |
| D | Strafe right | Right arrow | Yaw right |

Directions are relative to the aircraft, not the map or camera image. ArduPilot controls the pitch and bank required for the requested velocity. Keys do not command raw motor outputs or attitude angles.

Release Space to send zero movement. Losing focus, hiding/closing the tab or losing the client revokes movement through the independent 300 ms server lease. A second client cannot take the existing lease. If the lease expires, return to observed GUIDED and explicitly acquire a new lease. **Release keyboard control** also revokes it.

The layout selector also offers RC Mode 2. Changing layouts releases the current lease. Keys typed in form fields or confirmation dialogs are not flight input. Browser keyboard shortcuts and OS shortcuts can remove focus; the watchdog still applies.

## Create a waypoint mission

Create and upload missions while disarmed. Click the map to place points, set mission altitude, and use **Clear**, **Export** or **Import** as needed. An imported mission must use version 1, WORLD_ENU and relative_home altitude reference.

Select **Upload & verify mission**. Wait for every item to be read back and verified from the FC. A successful upload is more than an upload ACK. The generated route contains home, takeoff, your waypoints and final RTL. Select GUIDED and arm, then **Start verified mission** and confirm.

**Pause** stops task authority and requests HOLD with healthy navigation. **Cancel** ends the task. A resume requires explicit confirmation and valid navigation/authority conditions; it does not bypass upload verification. If a safety stop leaves the FC in BRAKE, select GUIDED where required before resuming. Simulation reset invalidates the prior mission verification.

## Track and follow a target

Drag a rectangle in the camera image to select a textured ROI. This creates a CameraDrone tracking overlay; it grants no flight authority. **Clear ROI** clears that overlay.

Metric follow is a separate experimental SIM task. It requires a calibrated front camera, a fresh pose for the configured known-size ArUco marker, airborne GUIDED operation and exclusive task authority. The supplied scene uses dictionary 4x4_50, marker 7, with a 1 m black-border marker and a surrounding white quiet zone. The target is a moving visual fiducial, not a dynamic road vehicle.

Set **Follow distance** and select **Enable metric follow**. The controller derives distance and bearing from pixels and camera calibration; it does not receive world target coordinates. Altitude remains with the FC. Target loss, stale frames, a changed camera source, unsafe navigation or another observed FC mode stops follow. Restoring the image does not resume it; reacquire the marker and start explicitly. Consult the acceptance results before treating the feature as commissioned.

## Experimental precision landing in SIM

Precision landing uses the down camera, ArUco marker 42, known size 1 m, calibrated image pose and MAVLink LANDING_TARGET in body FRD. ArduPilot owns the landing controller. This workflow is gated separately from ordinary landing.

1. While connected and disarmed, open **Landing** and select **Verify SIM landing parameters**. Wait for VERIFIED. Any mismatched or missing FC parameter blocks the task; reconnect/reset requires a new readback.
2. Take off and position above the pad, initially 8 m high and no more than 2 m horizontally offset for the nominal evaluation.
3. Select **Down**. Changing the camera revokes existing authority and can request HOLD. Return to observed GUIDED before starting the landing task.
4. Wait for a fresh, calibrated down-camera marker pose. Select **Start precision landing** and confirm.
5. The companion first streams validated target observations while holding; it then requests FC LAND. Follow the task phase and observed FC state through touchdown and disarm.

Above the final-descent boundary, sustained marker loss stops target packets and requests BRAKE; explicit cancel also requests BRAKE during precision LAND. A brief missed detection sends no new target packet and may be bridged only within the observation TTL. Below the reviewed 2 m boundary, a centered approach with a fresh simulated downward range sensor allows FC-owned final descent as the marker leaves the camera field of view.

The SIM profile explicitly uses PLND_TYPE=1 (MAVLink), reviewed camera offsets and FC parameter readback. FC PLND_STRICT=0 preserves ordinary LAND/RTL without a visible marker; if the companion is unavailable, the FC's own landing and GCS-loss policy remains authoritative. The companion cannot issue an abort after it has died. Nominal landings, marker loss at multiple heights and abort must be measured independently; see the acceptance ledger for current results. This SIM profile is rejected on HW.

## Cameras, snapshots and recording

Use **Front** (60° HFOV) or **Down** (90° HFOV) to select the active rendered camera. Their intrinsic calibrations are distinct. Camera changes revoke previous control and invalidate observations. Use **Snapshot** for a fresh local image; stale external frames are rejected. **Record** starts local recording; select **Stop recording** to finalize the MP4. Inspect media in **Camera Studio**. A recorder failure appears below the video controls and stops recording while live capture continues. Resolve the storage/encoder cause, then explicitly start a new recording.

The **Camera settings** panel below the onboard preview exposes CameraDrone's stream, exposure, white balance, color/ISP and focus settings directly in the flight deck. Changes save automatically on the active camera. **Flip / rotation → Upside down (180° flip)** corrects an inverted camera at capture, including saved photos and video. Manual exposure and color gains become available when their automatic mode is disabled; manual lens position requires manual focus. **Run autofocus** starts a single focus cycle. Unsupported sensor controls and writes during replay are disabled. Stop recording and RTP before changing capture format, orientation, HDR or encoder bitrate. Measured exposure, gain and lens position appear below the controls.

Camera Studio preserves the embedded CameraDrone source controls, presets, preview, recordings and media browser. Open **Full Camera Studio** for these additional workflows. Synthetic laboratory and replay sources are labeled separately. Changing image geometry invalidates calibration; selecting another camera alone does not repair an invalid calibration. Do not enable metric control until valid geometry is restored and observations have been reacquired.

## Worlds, receiver takeover and replay

The supplied offline worlds are Field, Urban and Landing. Stop the current simulation before starting another. World changes require no active task/lease; pause/reset revoke authority and do not automatically resume it. Reset restarts the owned Gazebo/SITL scene with the same seed, cancels old tasks and requires fresh navigation and commissioning. The Urban scene provides buildings for visual occlusion. Simulator Start is a lifecycle operation, not a flight command.

**Virtual RC → LOITER** exercises an independent simulated receiver. Observed RC mode takeover ends application task/keyboard control. **Release RC** releases the virtual input; it does not restore GUIDED or a previous task. This test does not establish physical receiver readiness.

Choose a recorded session and select **Open read-only replay** to inspect telemetry and commands. Replay disables flight mutations and never retransmits stored commands. Return to live view before issuing new commands. Diagnostics and exported profiles omit the private companion token.

## Stop and recover

```bash
./scripts/stop_sim.sh
./scripts/stop_app.sh
```

These commands affect only recorded, identity-checked process groups. For an in-flight SIM task, use HOLD or LAND before stopping if you want an observed flight completion rather than terminating the simulation. Startup always requires fresh authority; no lease/task is restored from a previous process.

| Symptom | Action |
| --- | --- |
| Gazebo Python import fails with protobuf descriptor errors | Run the project scripts, which exclude user-site packages; rerun bootstrap to populate `.venv`. Do not downgrade another application's packages. |
| No Gazebo camera | Check `doctor.sh`, simulator child logs and the selected source. Build the pinned plugin with bootstrap `--simulation`. |
| Cold-start arm rejection | Read the FC reason; wait for gyro/GPS/EKF initialization. Keep arming checks enabled. |
| GUIDED required after a stop/camera change | Select GUIDED explicitly, then acquire new authority/start a task. |
| Mission readback mismatch/timeout | Keep the vehicle disarmed, inspect the error and explicitly retry upload. |
| Precision landing parameter mismatch | Use the reviewed SIM defaults, restart SITL, reconnect and verify again while disarmed. |
| Stale video | Check simulator pause/load and camera health. Restore fresh frames, reacquire and explicitly restart visual control. |
| Application unavailable after process failure | Read `runtime/app/*.log`; restart with `run_app.sh`, connect explicitly and inspect FC state before new actions. |
| Ports occupied | Inspect existing owned services; use project stop scripts rather than terminating unrelated applications. |

## Run verification

```bash
./scripts/run_acceptance.sh --suite core
source scripts/_env.sh
"$DRONECONTROL_PYTHON" tests/sitl/rendered_check.py
"$DRONECONTROL_PYTHON" tests/sitl/mission_check.py --fly --output artifacts/gazebo-four-point-mission.json
"$DRONECONTROL_PYTHON" tests/sitl/precision_check.py
"$DRONECONTROL_PYTHON" tests/sitl/camera_soak.py
```

The explicit flight scripts really arm and move the local simulated aircraft. Start them separately, with the vehicle disarmed and no other flight test/client holding authority. Never run concurrent control tests. The camera soak is read-only and may observe a flight test. Raw runtime data and large artifacts remain local; checked-in summaries identify what actually passed, failed or was not run.
