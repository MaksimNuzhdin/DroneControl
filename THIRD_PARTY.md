# Third-party notices

This project's original code, procedural textures and marker compositions use the MIT license. Dependencies retain their own licenses and notices; no upstream license is replaced.

| Component | Source / role | License and version evidence |
| --- | --- | --- |
| CameraDrone | https://github.com/MaksimNuzhdin/CameraDrone — camera host, sources, vision, recording, storage, RTP | MIT; pinned `91151b2f19697fa2530e5819f53b52bb7f95db7a`; upstream LICENSE and THIRD_PARTY.md retained |
| ArduPilot | https://github.com/ArduPilot/ardupilot — genuine FC/SITL | GPL-3.0-or-later; Copter 4.6.3 SHA in dependencies.lock.json; separate executable |
| ardupilot_gazebo | https://github.com/ArduPilot/ardupilot_gazebo — official physics bridge and Iris assets | LGPL-3.0; pinned SHA and upstream LICENSE.md retained; asset-specific provenance remains with the upstream checkout |
| Gazebo Harmonic | https://gazebosim.org — rendering, physics, sensors, messages and transport | Installed separately; retain component licenses |
| Flask / Werkzeug / Jinja / MarkupSafe / Click / itsdangerous / Blinker | Local HTTP services and templates | BSD licenses; pinned Python versions in requirements.lock |
| pymavlink | https://github.com/ArduPilot/pymavlink — MAVLink protocol | LGPL-3.0; 2.4.49 |
| pyserial | https://github.com/pyserial/pyserial — serial transport | BSD-3-Clause; 3.5 |
| OpenCV contrib headless | https://opencv.org — camera processing and ArUco | Apache-2.0 for selected OpenCV 4.10.0 package; retain bundled notices |
| NumPy | https://numpy.org — image/numeric arrays | BSD-3-Clause; 1.26.4 |
| Requests and its dependencies | HTTP between local services | Component licenses retained; exact versions in requirements.lock |
| GStreamer / x264 / codecs | Host recording and existing RTP tests | Installed separately; plugin/codec licenses vary, including LGPL/GPL |
| Original local scene textures and markers | scripts/generate_worlds.py | MIT; deterministic asset hashes in simulation/assets/manifest.json |

CameraDrone's MobileNet-SSD weights and Haar cascade carry their upstream notices; see its THIRD_PARTY.md and model license. DroneControl does not download new ML weights, maps or sample photographs for its baseline. Marker estimation requires no learned model. No external fonts, paid maps, Fuel URLs or frontend CDN are required at runtime.

This implementation is AI-assisted. No upstream changes have been published and no remote repository or release has been created.
