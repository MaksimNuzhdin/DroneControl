# Implementation status

The application, source and documentation are in English. The original Russian specification is preserved. Full P0/P1 acceptance is tracked independently from implementation and is not yet complete. No hardware flight is claimed.

## Working application

- Flight Deck: **http://127.0.0.1:8766/**. The separate CameraDrone service on 8765 is preserved.
- Actual Gazebo Harmonic / ArduCopter 4.6.3 integration, front/down onboard video, independent ground/companion processes, exclusive command authority and a nominal 20 Hz watchdog.
- Requested keyboard mapping: **W/S ascend/descend, A/D strafe, ↑/↓ forward/back, ←/→ yaw, Space dead-man**.
- Observed arm/takeoff/HOLD/LAND/RTL, command ACK versus completion, verified mission upload/readback, route execution, image-only metric follow, local snapshots/MP4, diagnostics, profiles and read-only replay.
- Experimental SIM precision landing: explicit PLND parameter readback, calibrated image pose, FC-owned LAND, sustained target-loss abort above final descent, and independently scored native touchdown contacts.
- Three local worlds and assets; no Fuel/CDN dependency at runtime. The target is a pose-driven visual fiducial, not a dynamic car model.
- Whitelisted SIM GPS/battery/link/storage faults, original-parameter restoration and independent virtual RC. HW rejects these controls.

## Measured evidence

| Scenario | Current result |
| --- | --- |
| Software regression | **78 PASS**: 38 unit/keyboard, 21 integration, 19 CameraDrone |
| Rendered manual flight | **PASS**: takeoff, translation, yaw with corresponding image changes, HOLD, landing/disarm |
| Rendered 2 m/s stopping | **PASS**, below 0.3 m/s in **1.88 s** after intention expiry |
| Actual browser key release / tab close | **PASS**, stop in **1.73 / 1.62 s** |
| Native focus/visibility loss | Automation did not deliver native focus loss; manual desktop-browser timing remains |
| Four-waypoint rendered mission | **PASS**, waypoint errors **0.03–0.67 m**, RTL and touchdown/disarm; pause/resume/cancel and ten-second non-restoration also PASS |
| Camera 10-minute reference profile | **PASS**, source **26.63 FPS**, prepared preview **13.51 FPS**, mean RTF **0.906**, queue one, bounded companion RSS |
| Browser display / state refresh | **13.77 FPS / 5.57 Hz** measured from actual DOM display updates |
| Request latency under recording/CV | **PASS**, localhost p95 **44.42 ms** |
| Rendered follow | Seeds 7, 9 and 11 passed 60 s each; p95 range error **1.31–1.34 m**, visibility **100%** |
| Precision landing | **Five of five PASS**, offsets 0–2 m, native touchdown errors **0.003–0.009 m**; loss/recovery/abort checks separate |
| Ground / companion crash in rendered flight | **PASS**, ground-loss stop **1.80 s**; independent receiver observed FC RTL/disarm after companion SIGKILL |
| OS ENOSPC / encoder failure | **PASS**, visible errors, live flight loop/capture, successful recording recovery |
| Mixed 30-minute development run | Completed without crash/API errors; bounded queue/companion RSS. Overall **FAIL** because mixed old/new profiles averaged RTF **0.881**; final stable run pending |
| Physical FC, receiver, Pi/camera | **NOT RUN** |

Gazebo system dependencies and hardware rendering are installed and verified. They are no longer blockers. The reference control profile uses 700 Hz physics/IMU and a 350 Hz FC scheduler, with stock arming checks enabled. Front HFOV is 60°; downward HFOV is 90° with its own intrinsics.

## Documentation and continuation

Start with the [user guide](docs/USER_GUIDE.md). [Validation](docs/VALIDATION.md), the [failsafe matrix](docs/FAILSAFE_MATRIX.md) and the [remaining checklist](docs/STATUS_CHECKLIST.md) distinguish measured results, failed baselines and pending checks. Large raw evidence, media, tokens and builds stay in ignored local runtime/artifact directories.

Pinned CameraDrone is extended through a reproducible checked-in patch; its modified submodule worktree is expected. The neighboring CameraDrone and ArduPilot projects are untouched. Startup remains disconnected and restores no command authority, arm state or task.
