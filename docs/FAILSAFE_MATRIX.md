# Failsafe matrix

Application watchdogs supplement FC failsafes. They are not a certification of real flight behavior. `NOT RUN` means no physical/rendered acceptance evidence exists.

| Event | Detection / deadline | Executor and reaction | UI / resume condition | Evidence |
| --- | --- | --- | --- | --- |
| Keyboard intention stops, lease expires | 300 ms monotonic TTL, 20 Hz loop | Companion zeros intentions, revokes generation, requests BRAKE when navigation is healthy | NONE / expired; explicit acquisition | Unit and integration PASS; real stopping-time test retained separately |
| Browser closes / loses focus | Blur/visibility/pagehide plus backend TTL | Browser attempts release; companion remains authoritative even without keyup | Explicit acquisition, no recovery of old token | Backend TTL integration PASS; full browser timing NOT RUN |
| Ground process dies | Keyboard TTL; stale camera observation after 500 ms | Companion continues, stops follow and revoked keyboard control | Ground unavailable; new permission after restart | Independent-process architecture; full scenario NOT RUN |
| Companion dies | FC GCS timeout 5 s; GUIDED timeout 1 s in SIM | Actual FC executes configured GCS/GUIDED response; dead companion sends nothing | Ground unavailable; restart disconnected with no lease/task restoration | Real pinned SITL SIGKILL / FC RTL and disarm PASS; full rendered/HW loss tests NOT RUN |
| MAVLink heartbeat absent | 2 s, configurable | Companion stops application setpoints; FC owns link-loss behavior | MAVLink stale; explicit connect/control | Transport/clock unit tests PASS; rendered failure NOT RUN |
| Position / GPS / EKF unhealthy | Fresh position <= 2 s, GPS 3D and EKF flags | Stop task intentions; no universal RTL when navigation is bad | Reason displayed; preconditions and explicit task start required | Admission and tick gates implemented; FC fault injection NOT RUN |
| Camera stream/analysis stale | Observation receive age > 500 ms or duplicate frame | Stop follow, revoke task authority, request safe HOLD with healthy nav | Stale video / PAUSED; reacquire and start explicitly | External-stall and follow-loss integration PASS |
| Target identity/range lost | Missing marker, excessive reprojection/range uncertainty | Stop new follow intentions; HOLD | PAUSED; no switching to a similar object | Image estimator and loss integration PASS; occlusion flight NOT RUN |
| Landing marker lost | Must be a commissioned FC precision-landing policy | Precision flight is currently inhibited rather than relying on an unverified abort | Readiness failure | A11 BLOCKED |
| Low battery | Observed percentage < 15 for application task gate | Companion stops task; configured FC battery failsafe remains primary | Task reason; explicit new start after recovery | Gate implemented; FC battery scenario NOT RUN |
| Task fence exceeded | Fresh local position beyond radius/maximum altitude | Revoke task, stop and request BRAKE with healthy nav; SIM FC fence is independent | Envelope error; explicit new start | Validation tested; rendered fence NOT RUN |
| Autopilot command denied / times out | COMMAND_ACK or 8 s deadline; takeoff 40 s | Record rejected/timed_out, fail dependent task | Show ACK/result/pre-arm text; explicit new request | Transport tests and real FC pre-arm rejection observed |
| Simulation pause/reset | Explicit world-control request before pause; frame epoch on rewind | Revoke authority, clear tracking; no auto-resume | PAUSED/reset reason | Lease/epoch tests PASS; actual Gazebo NOT RUN |
| RC mode takeover | Observed FC mode leaves task-controlled modes | Immediately revoke lease and stop application loop; never restore GUIDED | Pilot/FC mode displayed | Integration and real virtual-RC flight / 10 s non-restoration PASS; physical receiver NOT RUN |
| Second client / old sequence | Admission and every intention | Reject conflicting lease and duplicate/out-of-order/old-generation packets | Conflict message | Unit/integration PASS |
| Disk full / journal limit | Bounded writer queue, 128 MB/session, 256 MB total and 256 MB minimum free | Recording stops; flight loop remains independent; no automatic user-file deletion | Journal error | Implementation and unit structure; real full-disk scenario NOT RUN |
| Camera recorder failure | CameraDrone bounded queue / media lifecycle | Camera recorder finalizes or reports error; separate process from flight loop | Camera error; manual recorder recovery | CameraDrone regression PASS; disk-full recorder scenario NOT RUN |

The baseline includes one GCS heartbeat owner (`255/191`). Virtual RC does not transmit a GCS heartbeat. Running MAVProxy or another heartbeat source can prevent the expected GCS failure condition; document those sources before interpreting a crash test.
