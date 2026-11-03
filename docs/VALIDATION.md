# Validation evidence and limitations

Validation began on 2026-11-03. Software contracts, internal-physics SITL, rendered Gazebo and physical hardware results are separate. [STATUS.md](../STATUS.md) and [VALIDATION_SUMMARY.json](VALIDATION_SUMMARY.json) contain the current compact results. Large raw logs, frame sequences, telemetry and recordings remain under ignored `artifacts/` and `runtime/`.

## Reference environment

Ubuntu 22.04 x86_64, Intel i7-8700 (12 logical CPUs), UHD Graphics 630 and approximately 64 GB RAM. GLX and Gazebo EGL/Ogre2 logs confirm the Intel hardware renderer. Gazebo sim 8.15.0, transport 13.6.0, msgs 10.4.0 and CMake 3.22.1 are installed. Their earlier absence has been resolved.

ArduCopter 4.6.3 is pinned at `92b0cd788ec29406f26c6f9c31d5ceedbd1cc538`; the local binary SHA-256 is `82f171f82b0bdcddc5760569696b7c71a56f59e64106a8a7b0e67d0784e8fe63`. The official Gazebo plugin is pinned at `f116b03552d05c8d0b0bed5ed67033a1183121d1`. CameraDrone is pinned at `91151b2f19697fa2530e5819f53b52bb7f95db7a` plus the checked-in reproducible extension patch.

The current SIM reference pairs 500 Hz physics/IMU with a 250 Hz FC scheduler. The completed 30-minute mixed stability run used the earlier 700/350 Hz pair; profile provenance is recorded separately. Stock arming checks remain enabled. Both onboard sensors retain nominal 1280×720 at 30 Hz; front HFOV is 60° and downward HFOV is 90°. Native CameraInfo intrinsics were compared with estimator calibration: approximately fx=1108.5126 front and fx=640 down. MSAA and shadows are disabled. OpenCV has one worker thread per process. The companion retains its own nominal 20 Hz loop. The independent user CameraDrone service on 8765 remains running as background load.

The virtualenv exposes apt-installed Gazebo bindings through system site packages, installs locked application dependencies locally, and excludes unrelated user-site packages. This avoids the incompatible user protobuf package found during integration. No global Python package downgrade was required.

## Reproduction

Follow [USER_GUIDE.md](USER_GUIDE.md) for installation and flight operation. Default regression does not fly:

```bash
./scripts/bootstrap.sh
./scripts/run_acceptance.sh --suite core
```

The keyboard mapping test requires Node.js (CI uses Node 22). If Node is outside PATH, set `DRONECONTROL_NODE` to its absolute executable path. Do not count a skipped JavaScript check as executed.

Explicit scripts under `tests/sitl/` arm/fly only the isolated loopback SIM. Start the app and rendered world, connect SIM, wait for navigation and begin disarmed. Run one flight script at a time; they share a process-lifetime file lock.

```bash
source scripts/_env.sh
"$DRONECONTROL_PYTHON" tests/sitl/rendered_check.py
"$DRONECONTROL_PYTHON" tests/sitl/mission_check.py --fly
"$DRONECONTROL_PYTHON" tests/sitl/mission_interruptions.py
"$DRONECONTROL_PYTHON" tests/sitl/follow_check.py
"$DRONECONTROL_PYTHON" tests/sitl/precision_check.py --east 1
"$DRONECONTROL_PYTHON" tests/sitl/storage_fault_check.py
"$DRONECONTROL_PYTHON" tests/sitl/sensor_fault_check.py --kind low_battery
./scripts/run_acceptance.sh --suite rendering
```

The rendering evidence runner exits 2 while any full acceptance gate remains incomplete. Core passing never substitutes for full acceptance. Remote GitHub Actions runs the same core suite with Node 22 and publishes raw reports. The compact summary identifies the separately observed remote run; CI does not simulate rendered acceptance.

## Software regression

**80 checks passed:** 39 unit/keyboard, 22 integration and 19 unchanged CameraDrone regression tests. Tests cover frame transforms and finite/range validation, actual two-stick JavaScript mapping, authority TTL/generations/order, two-client conflict, command idempotency and ACK/observation, mission protocol/readback/retries, bounded camera queues, exact JPEG metadata, stalled-source freshness, geometry invalidation, camera-generation races, read-only replay, secret isolation, HTTP guards and pseudoterminal MAVLink parsing.

New coverage includes bounded PLND readback, wrong-FC filtering, SIM parameter original-value retention/readback/restore, disconnect cancellation, a real rendered marker fixture that exposed range bias, and separate nadir intrinsics. CameraDrone regression includes local H.264/RTP encode/decode, MP4/sidecars, snapshots, replay, presets and lazy hardware imports. Physical Pi/RF tests are excluded.

## Rendered measurements

| Measurement | Evidence |
| --- | --- |
| Actual JSON-physics flight | `gazebo-flight.json`: 10 m takeoff, translation, yaw/image change, HOLD, landing/disarm; request p95 53.26 ms |
| 2 m/s intention expiry | Speed below 0.3 m/s in 1.77 s; authority revoked in 0.21 s |
| Actual browser release / close | `gazebo-browser-release.json` / `gazebo-browser-close.json`: stop in 1.69 / 1.62 s |
| Four waypoints | `gazebo-four-point-mission-final.json`: waypoint errors 0.59, 0.73, 0.65, 0.06 m; observed RTL, native touchdown contact and disarm |
| Final 10-minute FIELD rendering | `gazebo-camera-baseline-stable.json`: source 29.10 FPS, prepared preview 14.36 FPS, mean RTF 0.973, queue ≤1, companion RSS 172.02→172.93 MB |
| Actual browser preview | `gazebo-browser-preview.json`: 13.77 decoded unique displayed frames/s |
| Actual state refresh | `gazebo-ui-refresh.json`: 5.57 DOM state updates/s |
| Command requests during recording/CV | `gazebo-command-load.json`: p95 44.42 ms |
| Recorded onboard video | `gazebo-recording-decoded.json`: all 9,495 frames decoded, 1280×720, no reported recorder drops |
| Owned ground / companion crash | `gazebo-ground-crash.json` / `gazebo-companion-crash.json`: ground-loss authority revoke 0.22 s, stop 1.80 s; FC independently observed RTL/disarm after companion SIGKILL |
| Real ENOSPC and encoder failure | `gazebo-storage-faults.json`: visible OS/encoder errors, live camera and flight heartbeat, subsequent recording succeeds |

A03 uses a separate ten-minute baseline FIELD run without recording; its source/preview/RTF thresholds are unchanged. A14 scores thirty-minute mixed-session stability and memory, including the encoder. The raw combined stress report retains its own aggregate result even when throughput under recording differs from baseline.

Profile provenance: browser lifecycle/display, request-load, crash/fault, virtual RC and native Urban occlusion reports were collected on the 350/700 Hz reference. The final 250/500 Hz profile separately repeats rendered expiry/flight, four-waypoint flight, five nominal landings, three follow seeds, marker loss/abort and the ten-minute baseline. The 30-minute stability result is also explicitly a 350/700 Hz result. These older reports are retained with their original scope rather than represented as reruns.

Source FPS, prepared-preview FPS and browser-displayed FPS are distinct measurements. Preview age is local receipt age; it is not claimed as exposure-to-display latency. RTF is native simulation statistics. Ground truth and contacts belong only to evaluators and do not enter flight/vision control.

## Final visual-task repeatability

The final 250/500 Hz profile passed all five nominal precision trials (seeds 7–11, east offsets 0/0.5/1/1.5/2 m). Independent Gazebo touchdown errors were 0.0098, 0.0095, 0.0169, 0.0029 and 0.0065 m. Each trial required fresh native contact, observed ON_GROUND and disarm. LANDING was exercised by seeds 7 and 10, FIELD by 8 and 11, and URBAN by 9. These are deterministic simulator results, not physical landing-accuracy claims.

Follow seeds 7/9/11 each completed at least 60 simulation seconds at an 8 m requested distance. Visibility was 100%, center-error p95 was 2.07–2.31% of image width, and range-error p95 was 1.31–1.34 m. Actual source freeze produced observed BRAKE in 0.63–0.68 s; restored frames did not resume the task. Native Urban building occlusion/reappearance has separate evidence. Its reported additional wait after PAUSED is not the full occlusion-to-stop latency.

## Failed baselines and fixes

- Initial internal-physics and rendered stop tests failed the three-second threshold. SIM position shaping was tuned and the final rendered check passed; earlier failures remain local artifacts.
- A 2.5 ms physics step failed stock gyro-rate arming checks and was rejected. Intermediate 400/800 Hz profiles missed the RTF target. The explicit 350/700 Hz reference passed its ten-minute run.
- The original marker quad included a dim quiet zone against bright sky, biasing range by roughly 14%. AprilTag corner extraction plus iterative PnP fixed the rendered fixture and metric follow. The downward detector has a subpixel fallback for tilted boards.
- Narrow 60° downward-FOV trials lost the marker when FC attitude corrections moved it beyond the image edge. The down lens was widened to 90° with independent calibrated intrinsics. Five-run acceptance uses the new profile; old failures are retained rather than relabeled.
- Initial Kalman PLND trials oscillated; the reviewed SIM profile uses the FC raw-sensor estimator for external PnP measurements. This is not a custom descent controller.
- In-app MJPEG initially held the first image. Flight Deck now uses bounded unique-JPEG requests and decoded replacement; actual displayed FPS is measured.
- Creating/hiding an automated in-app tab did not generate real native blur/visibility loss. Those attempts failed as test stimuli. Release and tab-close were actually exercised; desktop focus-loss timing remains a separate manual gap.
- A completed 30-minute mixed development session had no API errors/crash, bounded queue and companion RSS growth of about 10%, but mean RTF was 0.881 while profiles changed. Its overall result remains FAIL. The subsequent stable 700/350 Hz mixed run completed 30 minutes without API errors or process restarts. Queue depth stayed at one; companion/ground/Gazebo/SITL RSS grew 4.83%/9.51%/0.02%/2.53%. Its raw combined report remains FAIL because mean RTF was 0.869; the separate baseline also missed 0.9 at 0.868. The final 500/250 Hz profile was selected to address throughput, with unchanged acceptance thresholds.

An in-place Harmonic reset also stopped native contact publishers. The failed mission/contact check and interrupted measurement are retained; the project now recreates owned SIM processes on Reset. The final world-control check confirms external rewind invalidation and recovered native contacts.

## Scope limits

The moving target is a deterministic pose-driven fiducial at demo flight height, not a dynamically colliding car. Precision landing is SIM-only and requires explicit disarmed commissioning/readback after every connection/reset. Full follow seeds, landing repeatability, native Urban occlusion and the rendered failure matrix are tracked in the current ledger; an implemented button is not evidence.

Physical FC/receiver/Pi operation, electrical setup, real camera calibration and real exposure-clock mapping are **NOT RUN**. See [HARDWARE_MIGRATION.md](HARDWARE_MIGRATION.md). Startup never restores authority, arming, takeoff or an old task.

## Prepared offline restart check

`tests/sitl/offline_restart_check.py` requires a separate, unused checkout with its own prepared virtualenv and SITL/plugin build directories. It checks that no default route exists and external TCP fails with ENETUNREACH/EHOSTUNREACH before starting anything. Two full app/simulator starts must yield fresh front/down 720p frames and actual FC navigation, initially without a connection, task or authority. It stops only processes it started.

On the reference host the test runs in an unprivileged user/network namespace. Loopback and a local multicast route support Gazebo discovery; the host network is untouched. Git objects may be cached locally, but source trees, virtualenv and build products are separate. Preparation/build occurs before disabling Internet access. Example inside that separate checkout:

```bash
unshare --user --map-root-user --net bash
ip link set lo up
ip link set lo multicast on
ip route add 224.0.0.0/4 dev lo
source scripts/_env.sh
"$DRONECONTROL_PYTHON" tests/sitl/offline_restart_check.py
exit
```

## Compact report and manual browser gap

After collecting evidence, run `./scripts/run_acceptance.sh --suite rendering`, then `python3 scripts/export_validation.py`. The exporter preserves PASS/FAIL/NOT RUN, profile provenance and failed baselines. It does not run flight tests or turn missing evidence into success.

A05 remains incomplete until a native browser focus/visibility transition is actually delivered during motion and the aircraft is measured below 0.3 m/s within three seconds. Use a regular desktop browser, acquire the SIM keyboard lease, hold Space+Up until approximately 2 m/s, then switch windows without first releasing the movement keys. Record the actual lifecycle transition and telemetry timing; repeat by switching tabs. Restoring focus must not reacquire control. Synthetic JavaScript event dispatch and hiding the automation panel do not establish this result.

Remote source CI passed for `8d69990b8bde6233af68306b6f1815f384c31c88`: [GitHub Actions run](https://github.com/MaksimNuzhdin/DroneControl/actions/runs/41742200136). The final documentation commit records these measured results separately.
