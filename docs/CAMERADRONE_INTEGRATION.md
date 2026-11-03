# CameraDrone integration audit

Upstream: https://github.com/MaksimNuzhdin/CameraDrone

Selected and independently verified upstream main on 2026-11-03: `91151b2f19697fa2530e5819f53b52bb7f95db7a`.
The neighboring CameraDrone workspace and its running service are preserved. This project uses its own pinned checkout in `third_party/CameraDrone`. The upstream MIT license and third-party notices remain in that checkout.

| Module | Disposition | Reason |
| --- | --- | --- |
| `host.py` | Reused with a small extension | Existing source/media/preset API and original Camera Studio UI; accepts an external frame source, uses explicit proxy routes, forwards per-JPEG metadata |
| `host_services.py` | Reused with a small extension | One CameraManager owner, authenticated local service, input library, presets; optional external source, no automatic restoration of Pi for the embedding application |
| `camera_api.py` | Reused with a small extension | Existing token contract and actions; adds `X-Camera-Frame` for metadata corresponding to the encoded JPEG |
| `backend.py` | Reused unchanged for future Pi operation | Lazy physical-engine import; never imported for SIM startup |
| `engine.py` | Reused unchanged for Pi | Sole physical CSI camera owner; physical tests are not run here |
| `offline.py` | Extended | Accepts a duck-typed external source while preserving synthetic/replay; unavailable sources yield no new capture; preview metadata, geometry invalidation and isolated recorder errors |
| `vision.py` | Reused unchanged | CPU analysis and manual ROI template tracker in both camera and companion; known-size marker estimator is a separate DroneControl component |
| `configuration.py` | Reused unchanged | Camera settings validation and capability filtering |
| `recording.py` | Extended | Bounded host H.264 queue/finalized MP4; failed-writer shutdown and an optional isolated test sink |
| `storage.py` | Reused unchanged | Atomic state, local input library and filename restrictions |
| `encoded_outputs.py`, `rtp.py` | Reused unchanged when Pi is explicitly selected | One physical encoder with recording/RTP fanout; not misrepresented as Gazebo transport |
| `airlink/` | Preserved, no real RF execution | Existing profiles, diagnostics and synthetic loopback regression |
| `tests/` | Executed unchanged | Offline regression before and after extension; hardware scripts are excluded |

## Reproducible extension

`patches/cameradrone-external-source.patch` is the complete extension relative to the pinned upstream revision. `scripts/prepare_dependencies.py` verifies the selected revision, applies the patch only once, and refuses to overwrite unrelated local changes when switching revisions. It checks the reverse patch before deciding the patch is already present.

The optional `frame_source` passed to `create_host_app` propagates to CameraManager and OfflineCamera. Its protocol is:

- `kind`, `name`: explicitly identify the source.
- `read()`: return a new BGR frame or `None`; never silently repeat the previous frame.
- `metadata`: identity/time/geometry of the returned frame.
- `invalidate_geometry()`: mark previous camera calibration and observations invalid.

The Gazebo adapter supplies this protocol. No Picamera2 ownership is added and no upstream source is duplicated into a divergent camera implementation. All camera data live in the DroneControl runtime directory; upstream source directories remain free of runtime tokens and recordings.

## API contracts

Existing `/api/status`, `/api/frame.jpg`, `/api/clock`, `/api/media`, `/stream.mjpg`, `/api/settings`, `/api/ai`, `/api/track`, camera actions, presets and replay remain available. The original Camera Studio is accessible at `/camera-studio`. The embedded source manager additionally accepts `{ "mode": "gazebo" }`. `hardware` remains false for Gazebo; an unavailable native source does not become synthetic.

Host writes retain `X-Camera-Client: 1`. DroneControl additionally verifies Origin/Host and its own client header for drone/task/simulation writes. Direct local camera API requests still require the private camera token. Browser JavaScript never receives that token.

`/api/transport` continues to reject Gazebo and synthetic sources. Simulation images use native Gazebo transport rather than incorrectly enabling the physical Pi RTP endpoint.

## Regression evidence

The unchanged pinned offline suite passed **19 tests** before the patch and **19 tests** after it, including real localhost GStreamer H.264/RTP decode, snapshot/MP4/sidecars, replay, presets, controls and lazy hardware imports. The project integration suite additionally checks external-frame stalls, JPEG identity, geometry invalidation, HTTP responsiveness and proxy token isolation. See `docs/VALIDATION.md` and local logs in `artifacts/`.

Physical Pi, actual Ethernet/RF and power-loss behavior are **NOT RUN** for DroneControl. Historical upstream results do not become DroneControl results.

Real Gazebo recordings were fully decoded as part of validation. The SIM recorder fault uses an optional `/dev/full` sink and verifies visible encoder failure, continued fresh capture/flight heartbeat, and successful subsequent recording. This does not fill or erase the user disk.
