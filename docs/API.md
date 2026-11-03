# HTTP API

Ground: `http://127.0.0.1:8766`. Companion: private loopback port 8767. The companion token is not a browser credential and is never returned to the UI.

All ground JSON writes require `Content-Type: application/json`, `X-Camera-Client: 1` and, for `/api/v1`, `X-DroneControl-Client: 1`. Origin must match the ground origin when supplied; cross-site writes and unrecognized Host headers are rejected. CORS is not opened. JSON bodies are limited to 16 KiB except CameraDrone input uploads. Numbers must be finite, schemas/frames/types are validated, and profile exports reject unknown secret fields.

| Method | Endpoint | Contract |
| --- | --- | --- |
| GET | `/api/v1/drone/state` | Profile, observed telemetry, authority, current task/mission, vision, trail, health and event sequence |
| GET | `/api/v1/drone/health` | Ground camera/native transport status; unavailable does not mean synthetic |
| GET / POST / PUT | `/api/v1/drone/profiles` | List or save a complete version-1 profile |
| DELETE | `/api/v1/drone/profiles/{id}` | Delete an inactive profile; active profile deletion is rejected |
| POST | `/api/v1/drone/connect` | `{profile_id, confirmed?}`; HW requires explicit confirmation; returns 202 connecting, not observed flight-ready |
| POST | `/api/v1/drone/disconnect` | `{}`; revoke authority and close link |
| POST | `/api/v1/drone/commands` | `{action,request_id,confirmed?,altitude_m?}`; command ID returned with 202 |
| GET | `/api/v1/drone/commands/{id}` | `pending`, `accepted`, `observed`, `rejected`, `timed_out` or superseded `cancelled` |
| POST | `/api/v1/drone/lease/acquire` | `{owner,source:"KEYBOARD",confirmed:true}`; returns private lease token/generation/TTL |
| POST | `/api/v1/drone/lease/renew` | `{token,generation,sequence}` |
| POST | `/api/v1/drone/lease/release` | Same sequenced envelope; requests stop |
| POST | `/api/v1/drone/intentions` | Sequenced envelope plus `intention`; BODY_FRD normalized axes and boolean deadman |
| GET | `/api/v1/drone/events?after=N` | SSE snapshot, sequenced events and keepalive; reconnect has a snapshot even when old history was evicted |
| GET | `/api/v1/tasks` | Bounded task history with stable task IDs |
| POST | `/api/v1/tasks/start` | `{kind,request_id,confirmed:true,...}` |
| POST | `/api/v1/tasks/pause` / `cancel` | `{task_id}`; stop intentions and request navigation-valid HOLD |
| POST | `/api/v1/tasks/resume` | `{task_id,confirmed:true}`; revalidate all preconditions |
| POST | `/api/v1/tasks/track` | `{roi:{x,y,w,h}}` normalized image geometry, or `{roi:null}`; overlay permission is separate from follow flight |
| POST | `/api/v1/tasks/mission/validate` | `{points:[{east_m,north_m,altitude_m},...]}`; validate ENU envelope without upload |
| POST | `/api/v1/tasks/mission/upload` | Same payload; real mission exchange and full readback verification; disarmed only |
| POST | `/api/v1/tasks/follow/configure` | `{marker_id,marker_size_m,distance_m}`; stop authority first, then reacquire a calibrated image pose |
| GET | `/api/v1/drone/sessions` | Recorded JSONL sessions |
| GET | `/api/v1/drone/sessions/{id}` | Read-only JSONL; never reissues commands |
| GET | `/api/v1/drone/sessions/{id}.csv` | Read-only telemetry CSV with unit/reference names |
| GET | `/api/v1/drone/diagnostics` | Sanitized state, dependency revisions and recent events; no video/tokens |
| GET | `/api/v1/sim/status` | Owned process liveness, selected scenario and native camera status |
| POST | `/api/v1/sim/start` | `{world,seed?,headless?,sitl_only?}`; SIM only, no active task/lease |
| POST | `/api/v1/sim/stop` / `pause` / `resume` / `reset` | `{}`; ownership checks and permission revocation |
| POST | `/api/v1/sim/camera` | `{camera_id:"front"|"down"}`; revoke task and invalidate incompatible image history |
| POST | `/api/v1/sim/fault` | `{kind:"video_freeze",enabled:boolean}`; unknown fault types rejected |
| GET / POST | `/api/v1/sim/rc` | Independent virtual receiver status or `{roll,pitch,throttle,yaw,mode_pwm,enabled}`; 300 ms TTL, fixed SIM endpoint only |

Commands: `guided`, `arm`, `takeoff`, `hold`, `land`, `rtl`, `disarm`. Arm, GUIDED and takeoff need explicit confirmation. Force arm/disarm and termination are not exposed. Positive ACK and observed FC state are distinct. Landing mode observation is not proof of touchdown; use extended landed state and armed feedback to monitor completion.

Task kinds: `takeoff_hold`, `goto`, `mission`, `land`, `return_land`, `follow`, `precision_land`. Goto uses `east_m`, `north_m`, `altitude_m`. Takeoff needs `altitude_m`. Follow uses `distance_m` with the configured marker geometry. Precision landing currently returns a readiness conflict because FC PLND commissioning/loss acceptance is incomplete; it does not silently fall back to ordinary landing.

Errors are JSON `{error:...}`: 400 schema/type/range errors, 401 private companion authentication, 403 CSRF/Origin/Host, 404 unknown resource, 409 authority/state/readiness conflicts, 413 body limit, 503 unavailable service/transport. A command asynchronously rejected by the FC remains a `rejected` command resource; a 202 submission is not a success claim about flight.

```json
{
  "token": "returned only to the acquiring browser",
  "generation": 12,
  "sequence": 1,
  "intention": {
    "frame": "BODY_FRD",
    "forward": 1,
    "right": 0,
    "down": 0,
    "yaw_rate": 0,
    "deadman": true
  }
}
```

This example moves forward. The UI maps the user's right-stick ↑ to `forward=1`, W to `down=-1`, A to `right=-1`, and ← to `yaw_rate=-1`. Server limits convert normalized intentions into bounded SI velocities.

The compatible CameraDrone API remains under its existing `/api/...` paths and `/stream.mjpg`; it has explicit proxy routes and does not catch all `/api/v1` paths. `X-Camera-Frame` on JPEG responses describes the encoded preview's frame identity and timestamp domains. `/api/clock` retains upstream process clocks and must not be interpreted as Gazebo simulation time.

## Experimental SIM precision landing

`POST /api/v1/tasks/landing/commission` with `{"confirmed":true}` starts bounded, asynchronous readback of the reviewed `precision_landing.parameters` profile. It is accepted only on a connected, disarmed SIM vehicle without active authority/task. The endpoint does not write parameters; SITL boot defaults supply them. State is exposed as `landing_commission` in the drone snapshot: `unverified`, `reading`, `verified` or `failed`, with expected/observed values and a reason. Missing parameters exhaust four bounded request attempts. Every value must match; PLND_TYPE=3 (Gazebo truth backend) is rejected in favor of PLND_TYPE=1 (image-fed MAVLink).

Connect/disconnect and simulation reset invalidate commissioning. Verified missions are also invalidated on transport changes/reset. The optional SIM precision profile is not accepted as a hardware profile.

`POST /api/v1/tasks/start` with `kind:"precision_land"`, a unique `request_id` and `confirmed:true` requires airborne armed GUIDED, verified parameters and a fresh calibrated down-camera marker 42 pose. Phases are ACQUIRING, LANDING and FINAL_DESCENT. Target packets are emitted only for new validated frames. The FC owns descent; no competing application velocity packets are sent during this task.

Sustained target loss above final descent pauses and requests BRAKE. Pause/cancel can abort precision LAND; command observation remains separate from task state. Centered final descent below the reviewed boundary requires a fresh downward range sensor. PLND_STRICT=0 keeps normal LAND/RTL available without a marker. Rendered SIM marker-loss/reappearance and abort measurements are recorded in validation; this is not a hardware commissioning API.

## Isolated SIM fault injection

`POST /api/v1/sim/fault` accepts `kind`, boolean `enabled` and, for all faults other than `video_freeze`, `confirmed: true`. The selected profile must be SIM. Allowed kinds are `video_freeze`, `gps_loss`, `gps_glitch`, `low_battery`, `mavlink_blackout`, `journal_full` and `recorder_full`. Unknown parameters, arbitrary file paths and hardware fault writes are rejected.

Sensor injection first reads and retains the FC's original value, then writes the whitelisted SIM parameter and explicitly reads it back. `/api/v1/drone/state` exposes `simulation_faults.exchange` and `active`; a successful HTTP submission does not mean verification or a failsafe response has occurred. Disabling restores the observed original value. A transport change cancels an outstanding exchange; a new SIM resets defaults. Inspect observed FC telemetry/mode separately.

MAVLink blackout stops companion send/receive processing, including its GCS heartbeat. The separate virtual receiver can still observe the FC. Disabling blackout opens a fresh transport generation and does not restore authority or tasks. `journal_full` produces real OS ENOSPC using `/dev/full` in the background writer, without filling the disk. Disabling a failed journal creates a new journal session. `recorder_full` selects `/dev/full` as an encoder test sink; stop recording before changing this fault. Camera status exposes a persistent `recording_error`, while capture remains independent. Explicitly start a new recording after recovery.

Video freeze stalls the native source without sending a stop notification to the companion. Visual flight must stop through its independent observation-age watchdog; unfreezing supplies fresh images without granting authority.
