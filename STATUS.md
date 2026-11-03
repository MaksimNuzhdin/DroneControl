# Implementation status

English is used for the application, source, documentation and reports. The original Russian specification is preserved unchanged. This is a working implementation foundation with real internal-physics SITL evidence, **not complete P0/P1 acceptance**.

## Current usable result

- Ground UI: **http://127.0.0.1:8766/**. The independent existing CameraDrone service on 8765 is preserved.
- Separate ground and 20 Hz companion processes; one application MAVLink writer, sequenced monotonic leases, explicit confirmation, command IDs/ACK/observation, task lifecycle, mission protocol/readback/retries, event journal and read-only replay/export.
- User-selected two-stick layout: **W/S ascend/descend; A/D lateral left/right; ↑/↓ forward/back; ←/→ yaw left/right; Space dead-man**. Layout changes release the lease.
- CameraDrone pinned as a submodule at `91151b2f19697fa2530e5819f53b52bb7f95db7a`. Its external-source extension is reproducible in `patches/cameradrone-external-source.patch` and applied locally to that checkout. The submodule's modified working tree is expected from that patch.
- Genuine ArduCopter **4.6.3** built in this project at `92b0cd788ec29406f26c6f9c31d5ceedbd1cc538`. The neighboring ArduPilot and CameraDrone workspaces are not changed.
- Native Gazebo latest-frame adapter, two-camera model, three textured local worlds, known-size marker estimator and bounded follow/loss controller exist. Their rendered integration is not accepted.
- Precision-landing flight is inhibited pending FC PLND commissioning, validated rendered geometry and loss/abort acceptance. Pose estimation and LANDING_TARGET serialization alone do not count as a completed landing feature.

## Milestones

| Stage | State | Evidence / remaining work |
| --- | --- | --- |
| M0 Audit, pinning, environment | DONE | Upstream audit, dependency lock/patch, doctor, before/after CameraDrone regression, stable SITL built |
| M1 Shared flight/camera world | BLOCKED | Genuine SITL works; Gazebo/CMake/native bindings and renderer validation are missing |
| M2 UI and command authority | PARTIAL | Real arm/takeoff/movement/LAND, keyboard TTL, ACK observation, independent virtual RC takeover; stop-time threshold still fails |
| M3 Scenes, missions, recording | PARTIAL | Real four-waypoint mission/RTL/landing PASS; camera regression/recording/replay and three generated worlds; rendered collision/accuracy not run |
| M4 Visual follow | EXPERIMENTAL | Image-only known-size estimator, ROI overlay, bounded controller and loss/epoch tests; three-seed rendered metric evaluation absent |
| M5 Precision landing | INCOMPLETE | Marker pose and packet serializer; flight gated until commissioning and real five-run/loss/abort validation |
| M6 Regression and hardware guide | PARTIAL | Core regression, English documentation, local commits, hardware migration guide; full failure matrix and 30-minute rendered soak remain |

## Observed results

- Four-point mission: **PASS**, 106.8 s, actual SITL takeoff, waypoint events, RTL and observed touchdown/disarm; `artifacts/sitl-four-point-mission-confirmed-auto.json`.
- Independent virtual RC: **PASS**, 47.3 s, actual FC LOITER takeover and 10 s without restoring GUIDED, followed by normal landing; `artifacts/sitl-virtual-rc.json`. Physical RC NOT RUN.
- Keyboard lease expiry: authority revocation passes. Physical stop response: **FAIL**, about 0.31 m/s near the three-second threshold; `artifacts/sitl-tuned-flight.json`. Earlier failed baselines are preserved.
- **67 software checks PASS**: 29 unit/keyboard, 19 integration and 19 CameraDrone regression tests. Exact results are retained in `docs/VALIDATION_SUMMARY.json` and local acceptance logs.
- Abrupt companion crash: **PASS**, 85.3 s including settling/takeoff, identity-verified SIGKILL, independently observed FC RTL/disarm and restart without restored connection/task/lease; `artifacts/sitl-companion-crash.json`. The initial failed graceful-stop experiment is retained separately.

## Full acceptance ledger

| ID | Result | Evidence / reason |
| --- | --- | --- |
| A01 | BLOCKED | Clean Python/application bootstrap verified; clean rendered/offline setup not run |
| A02 | BLOCKED | Real FC flight exercised; corresponding Gazebo camera unavailable |
| A03 | BLOCKED | Queue/freshness contracts tested; rendered 720p30/RTF/10-minute measurements absent |
| A04 | NOT RUN | 20 Hz loop / 5 Hz UI implemented, actual request latency recorded; mixed CV/video/recording measurement absent |
| A05 | FAIL | Backend TTL works; physical stop target not yet achieved; rendered FIELD also absent |
| A06 | PASS | Two-client tests and real independent virtual-RC takeover / 10-second non-restoration; physical receiver NOT RUN |
| A07 | NOT RUN | Internal-physics four-point mission PASS; full rendered accuracy/contact/pause/cancel acceptance remains |
| A08 | BLOCKED | Three worlds generated/XML parsed, not launched in Gazebo |
| A09 | BLOCKED | Three metric follow runs absent |
| A10 | NOT RUN | Loss/freeze/epoch software gates pass; rendered occlusion flight absent |
| A11 | BLOCKED | Precision commissioning and five rendered landings absent |
| A12 | NOT RUN | Individual software/real-FC checks recorded; full failure matrix absent |
| A13 | PASS | 19 pinned CameraDrone offline tests before and after extension; physical Pi/RTP hardware NOT RUN |
| A14 | BLOCKED | 30-minute mixed rendered soak absent |
| A15 | PASS | Read-only replay, validation, ordering, stale authority, HW SIM-event isolation and sanitized diagnostics |

## Reproduce and continue

```bash
./scripts/bootstrap.sh
./scripts/build_sitl.sh
./scripts/run_app.sh
./scripts/run_sim.sh --world field --sitl-only
./scripts/run_acceptance.sh --suite core
./scripts/doctor.sh
```

The application starts disconnected and never restores authority, arming or an old task automatically. Test scripts explicitly connect only to this project's loopback SIM.

The host has a render device, but Gazebo/CMake and a verified renderer are unavailable. Installing them requires an interactive sudo password. The next environment step is `./scripts/install_system.sh`, followed by `./scripts/bootstrap.sh --simulation` and actual rendered M1 validation. The installer gives the official Gazebo repository instructions if needed. No password is requested or stored by the application.

Remaining software/acceptance work is listed concretely in `docs/STATUS_CHECKLIST.md`. Full results, failures and limits are in `docs/VALIDATION.md`. Local large reports and recordings stay under ignored `artifacts/` and `runtime/`.
