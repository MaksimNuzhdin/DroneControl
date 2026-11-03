# Validation evidence and limitations

Implementation date: 2026-11-03. All tests distinguish software contracts, genuine internal-physics SITL, and unexecuted rendered Gazebo acceptance. Full P0/P1 completion is **not claimed**.

## Reference machine and dependencies

- Host Ubuntu 22.04 x86_64, Intel i7-8700, 12 logical CPUs, Python 3.10.
- Host render device `/dev/dri/renderD128` exists; the sandbox hides it. No successful GL/EGL/Gazebo renderer probe or rendering performance is claimed.
- CameraDrone pinned at `91151b2f19697fa2530e5819f53b52bb7f95db7a` plus the checked-in external-frame patch.
- ArduCopter 4.6.3 built locally at `92b0cd788ec29406f26c6f9c31d5ceedbd1cc538`, gcc/g++ 11, four build jobs, no SFML linkage. Binary SHA-256: `82f171f82b0bdcddc5760569696b7c71a56f59e64106a8a7b0e67d0784e8fe63`.
- Python packages installed into the project virtualenv from `requirements.lock`, including OpenCV 4.10.0 and NumPy 1.26.4.
- Gazebo Harmonic, CMake and renderer diagnostic tools are absent. System installation requires an interactive sudo password. `scripts/install_system.sh` separates that operation from normal launch.
- The actual Gazebo/plugin pairing, 720p camera, real-time factor and load profile are not validated.

## Reproduction

```bash
./scripts/bootstrap.sh
./scripts/build_sitl.sh
./scripts/run_app.sh
./scripts/run_sim.sh --world field --sitl-only
# In the UI select SIM and Connect; wait for healthy observed navigation.
.venv/bin/python tests/sitl/mission_check.py
.venv/bin/python tests/sitl/flight_check.py
.venv/bin/python tests/sitl/mission_check.py --fly
./scripts/run_acceptance.sh --suite core
./scripts/run_acceptance.sh --suite rendering
./scripts/doctor.sh
```

The three explicit SITL scripts use only the fixed loopback SIM endpoint; `--fly` and `flight_check.py` actually arm/fly that simulated FC. They are excluded from default unittest discovery. Hardware scripts in CameraDrone are never part of core tests.

Core reports are written to `artifacts/acceptance-core.json` and named logs. A passing core report is not full acceptance. Rendering currently emits an incomplete ledger and exits 2. CI is configured but no remote CI result is claimed.

## Implemented and tested software contracts

Unit/integration checks cover coordinate signs and roundtrips, right-handed camera rotation, finite/range validation, normalized diagonal motion, the user's actual two-stick JavaScript mapping, dead-man zeroing, monotonic TTL and generations, duplicate/out-of-order rejection, two-client conflict, idempotent critical requests, ACK versus observation, command rejection/deadline, mission exchange/readback/retry budget, target identity/range gates, source rewind and a one-slot image queue.

Actual temporary HTTP tests cover camera proxy behavior, timestamped JPEG identity, lack of timestamp refresh on a stalled source, geometry invalidation, source labeling, token isolation, malformed JSON, Origin/CSRF/Host checks and replay reads with no FC connection. A real pseudoterminal exercises pymavlink serial parsing and a denied ACK without real hardware. Companion tests verify that malformed requests do not kill the flight loop, RC mode observation pauses a task, target loss never automatically resumes, and a paused/reset simulation does not restore authority.

The unchanged upstream CameraDrone suite passed 19 tests both before and after the extension. It exercises the synthetic/replay services, settings/capabilities, snapshots, finalized MP4 and sidecars, presets, lazy hardware imports, and genuine localhost GStreamer H.264/RTP encode/decode. The real Pi, RF and hardware power-loss checks are NOT RUN.

## Retained failures and fixes

- Sandbox-local sockets were initially denied. The same offline suite passed when run with authorized localhost access; the blocked initial log is retained.
- An initial ground startup collided with a host function name. The drone health endpoint now has its own endpoint ID.
- Port 8765 was occupied by the user's existing CameraDrone. DroneControl moved to 8766 and leaves that service intact.
- Empty external-frame polling initially held the camera lock while waiting. A source-unavailable exception now yields outside that lock; integration tests bound the HTTP response and verify timestamps do not advance without new frames.
- The pre-existing development SITL used SFML display components. A separate stable pinned SITL was built without them; optional OSD/LED windows are disabled in SIM configuration.
- ArduPilot intentionally exits if its parent dies. A one-shot CLI launch was therefore insufficient. A persistent process-owning simulator supervisor now remains alive and shuts down only its recorded children.
- Stable SITL requires the official `copter.parm` simulation calibration defaults in addition to project limits. Startup now supplies both pinned files. Arming checks remain enabled; missing calibration and GCS-failsafe rejections were preserved instead of bypassed.
- OpenCV 4.10 requires floating distortion arrays for `projectPoints`; the estimator now passes float64 explicitly.
- Mission item 0 is observed FC home in AMSL, while route altitudes are relative home. Readback verifies those references explicitly.
- Deprecated mission requests must still be answered with `MISSION_ITEM_INT`, as specified by the current MAVLink protocol. Sending legacy float coordinates exposed readback precision loss. Integer transmission and bounded protocol retries are tested; no tolerance was silently relaxed.
- RTL's unused position fields normalize to zero/global on ArduPilot. The prepared RTL item now uses that canonical form.
- Initial internal-physics stopping runs reached about 0.31–0.33 m/s around the 3-second threshold and failed. Those reports remain in `artifacts/`. SIM-only candidate velocity-loop tuning is recorded in `simulation/sitl.parm`; no stopping result is promoted to PASS without a new measured run. Rendered A05 remains incomplete regardless of internal-physics results.

## Acceptance ledger

The current machine-readable ledger is `artifacts/acceptance-core.json`. Criterion status must not be inferred from implemented buttons or unit tests.

| ID | Full criterion status | Current scope / missing evidence |
| --- | --- | --- |
| A01 | BLOCKED | Python/app bootstrap works; clean rendered setup and offline rendered restart not run |
| A02 | BLOCKED | Real ArduPilot commands and telemetry exercised; matching Gazebo onboard camera frames unavailable |
| A03 | BLOCKED | Latest-only ingress tested; 720p30, preview throughput, RTF and 10-minute rendered memory/queue test not run |
| A04 | NOT RUN | 20 Hz companion and 5 Hz state polling implemented; observed command request latency is recorded in SITL reports, mixed video/CV/recording p95 not measured |
| A05 | NOT RUN | Lease expiry verified; failed physical stopping baselines retained; rendered field threshold and browser-close timing remain |
| A06 | NOT RUN | Client conflict and FC-mode takeover tested in integration; independent virtual RC flight/10-second non-restoration and physical receiver evidence remain |
| A07 | NOT RUN | Mission protocol/readback and bounded retry tests; actual four-point mission results kept separately, no rendered collision/accuracy claim |
| A08 | BLOCKED | Three local worlds and assets generated/XML parsed; actual launch, camera occlusion and contacts not validated |
| A09 | BLOCKED | Image-only marker estimator and bounded controller tested; three 60-second rendered metric runs absent |
| A10 | NOT RUN | Loss/epoch/freshness software gates tested; rendered occlusion/freeze flight evidence absent |
| A11 | BLOCKED | Marker pose and LANDING_TARGET serializer exist; precision flight inhibited until PLND/loss/abort commissioning and five rendered landings |
| A12 | NOT RUN | Failure matrix and API/transport tests exist; complete FC-observed fault suite, including crash-in-air and full disk, remains |
| A13 | PASS | Pinned CameraDrone offline regression; physical Pi/RTP hardware NOT RUN |
| A14 | BLOCKED | 30-minute mixed rendered soak and RSS trend not run |
| A15 | PASS | Local replay, ordering/TTL/type/frame validation, HW SIM-event isolation and secret-free diagnostics tested |

## Known issues / experimental work

- Three generated worlds, nested Iris camera attachment, image topic pixel formats, scene contact sensors and target motion need actual Gazebo semantic/runtime verification.
- The target driver is a pose-controlled visual stimulus rather than a dynamically colliding car. Ground-truth outputs are isolated from the controller; quantitative follow/landing evaluators are not yet complete.
- Simulation status is process liveness; renderer health and real-time factor remain separate unknowns.
- Precision-landing flight is intentionally unavailable until its FC commissioning/loss policy is implemented and accepted. The current readiness conflict is visible in UI/API.
- Source geometry invalidation is conservative. Changing zoom/rotation requires explicitly restoring and verifying camera calibration before visual flight can be enabled.
- Actual hardware camera exposure-clock mapping, Pi performance, physical RC takeover, UART wiring and real flight remain unverified.
- Process stdout logs are local diagnostic files; flight JSONL has a bounded writer and storage cap. No user media is automatically deleted.

A real mission-upload test additionally exposed AUTO's default requirement to raise the pilot throttle before its takeoff item. The SIM-only profile now explicitly sets `AUTO_OPTIONS=2` (allow takeoff without raising throttle); arming is still explicit in GUIDED with all checks enabled. A task that unexpectedly disarms before waypoint completion is marked failed rather than remaining RUNNING until the general task deadline.

## Measured real-SITL results

- **Four-point mission: PASS**, 106.8 seconds, including complete integer-coordinate mission readback, actual takeoff/waypoint events, RTL, observed landing and disarm. Artifact: `artifacts/sitl-four-point-mission-confirmed-auto.json`. This is internal quad physics; rendered contact/accuracy acceptance remains open.
- **Independent virtual RC: PASS**, 47.3 seconds, including flight to 10 m, RC-channel mode takeover to LOITER, lease removal for the observed takeover reason, 10 seconds without restoration of GUIDED, and subsequent normal landing/disarm. Artifact: `artifacts/sitl-virtual-rc.json`. Physical receiver NOT RUN.
- **Stopping threshold: FAIL**, retained under `artifacts/sitl-tuned-flight.json`. Backend authority expires on time and the FC enters BRAKE, but measured speed is about 0.31 m/s near the three-second threshold. Candidate `PSC_VELXY_P=3` did not establish the required stopping result. Thresholds have not been relaxed.

The full A06 SIM criterion is now PASS with physical RC explicitly unrun. A05 is FAIL in the current evidence ledger. A07 remains incomplete for rendered position accuracy and collisions despite the real internal-physics mission passing.

The first companion-loss experiment used SIGTERM, so graceful shutdown legitimately sent HOLD before exit. ArduCopter's default `FS_OPTIONS` also permits continuing pilot-controlled modes, and the observed FC remained armed in BRAKE rather than RTL. This failed report is retained. The actual crash test was corrected to send SIGKILL only to the verified owned companion PID; SIM now explicitly sets `FS_OPTIONS=0` so the baseline does not silently inherit the firmware's continue-pilot-mode exception. Hardware policy remains separately commissioned.

- **Abrupt companion crash: PASS**, 85.3 s including fresh-SITL navigation settling, takeoff to 10 m, SIGKILL of the identity-verified owned companion, independently observed FC RTL and normal disarm, and companion restart with no connection/task/lease restoration. Artifact: `artifacts/sitl-companion-crash.json`. The observer transmits no GCS heartbeat. This passes one real-FC failure scenario; it does not complete A12's remaining GPS/EKF/battery/disk/video/pause cases.

Final core regression: **69 passing checks** — 29 unit/keyboard, 21 integration and 19 CameraDrone offline regression tests. `docs/VALIDATION_SUMMARY.json` contains the checked-in aggregate evidence and the full A01–A15 ledger. JavaScript syntax, shell syntax, Python compilation and idempotent Python/camera bootstrap also passed. A host doctor run correctly reports full simulation unavailable. The application was left running on 8766, observing a landed/disarmed pinned SITL with no task or control lease.

Final UI observation exposed an unnecessary inactive-Pi DNS lookup inside CameraDrone's source description. It could delay an otherwise accepted SIM connect response past the client timeout. Source descriptions now probe routing only after Pi is explicitly selected. A regression asserts that a SIM/Gazebo description does not resolve inactive hardware, and the final localhost connect timing is checked separately.

Removing the DNS delay exposed a first-frame preview edge case: a source switch immediately after an earlier preview could consume the only new external frame before the preview interval, then stall without producing any JPEG. The preview now always encodes when its current-generation JPEG is empty. The retained external-frame integration test caught this regression; its failed run is preserved separately. The source still does not fabricate or refresh frames during a stall.
