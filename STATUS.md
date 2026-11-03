# Implementation status

All application text, code, documentation and reports are English. The original Russian specification is preserved verbatim.

## Baseline — 2026-11-03

The starting workspace contains only the specification. CameraDrone upstream main was verified through GitHub and a new pinned checkout downloaded: `91151b2f19697fa2530e5819f53b52bb7f95db7a`. The adjacent CameraDrone workspace is not modified. The reference host is Ubuntu 22.04, Intel i7-8700 (12 threads), Python 3.10. No Gazebo executable or `/dev/dri` device is exposed. A prebuilt genuine ArduPilot SITL is available in an adjacent checkout at `988d7b01c75fc0d76990308d10a867f646b8e1e2`; it will only be used read-only, with runtime data inside this project.

## Milestones

| Stage | State | Evidence / remaining work |
| --- | --- | --- |
| M0 Audit and dependencies | IN PROGRESS | Specification and upstream contracts read; doctor and regression next |
| M1 Shared simulation and camera | NOT RUN | Gazebo / renderer currently unavailable |
| M2 UI and command authority | IN PROGRESS | Backend and UI implementation next |
| M3 Scenes, missions, recording | NOT RUN | Requires M1/M2 |
| M4 Visual follow | NOT RUN | Image-only estimator and loss gates required |
| M5 Precision landing | NOT RUN | Down camera, marker pose and real FC validation required |
| M6 Regression and hardware guide | NOT RUN | No hardware flight is authorized by application startup |

## Acceptance ledger

All A01–A15 start **NOT RUN**. Unit tests and transport doubles do not satisfy physical or rendered acceptance.

| ID | Criterion | Result | Reason |
| --- | --- | --- | --- |
| A01 | Clean setup / offline restart | NOT RUN | Dependencies being prepared |
| A02 | Real SITL/Gazebo closed loop | BLOCKED | Gazebo and renderer unavailable |
| A03 | 720p30 performance / bounded queues | BLOCKED | Rendered camera unavailable |
| A04 | Telemetry and request latency | NOT RUN | Implementation in progress |
| A05 | Keyboard stop / dead-man | NOT RUN | Real SITL stop still required |
| A06 | Lease conflict / RC takeover | NOT RUN | Virtual RC and FC observation required |
| A07 | Mission / upload failures | NOT RUN | Real FC mission protocol required |
| A08 | Three rendered scenes / occlusion | BLOCKED | Gazebo unavailable |
| A09 | Metric follow, three seeds | BLOCKED | Rendered calibrated target unavailable |
| A10 | Target loss / freeze | NOT RUN | Controller loss tests required |
| A11 | Five precision landings | BLOCKED | Rendered down camera unavailable |
| A12 | Failure matrix | NOT RUN | Supervisor and FC tests required |
| A13 | CameraDrone regression | NOT RUN | Pinned checkout downloaded |
| A14 | 30-minute mixed rendered soak | BLOCKED | Rendered simulation unavailable |
| A15 | Replay / validation / security | NOT RUN | Implementation in progress |
