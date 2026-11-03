# Remaining acceptance work

The environment is operational: Gazebo, native Python bindings, pinned plugin and hardware rendering have been verified. Actual rendered flight, waypoint execution, onboard recording, browser release/close and camera throughput are measured.

1. Five fixed-seed precision landings passed with the calibrated wider nadir lens. Complete actual marker-removal recovery at different heights and manual abort; retain failed narrow-lens and evaluator-fixture baselines.
2. Three 60-second follow seeds passed. Complete actual Urban building occlusion and explicit recovery without task resume. Native model/contact truth is evaluator-only.
3. Rendered mission pause/resume/cancel, virtual RC and ground/companion crash passed. Finish GPS/glitch/battery/link and world-control scenarios. Readback confirms injection; observed FC behavior confirms reaction.
4. Measure native desktop-browser blur/visibility loss. The in-app automation's tab creation/visibility control did not produce a real lifecycle transition; those attempts are not acceptance passes.
5. Run a stable final 30-minute mixed session with source/display/RTF, queues, per-process CPU/RSS and command latency. The earlier 30-minute development session failed its RTF threshold and remains recorded.
6. Verify clean checkout/bootstrap and offline rendered restart, then publish source, English user guide and compact evidence summaries to the new GitHub repository.
7. Hardware commissioning remains a separate future activity: actual receiver takeover, UART/electrical setup, camera timestamps/calibration, Pi performance and bench tests without propellers.

The application must continue to start without automatic connection, arming, takeoff or resuming an old lease/task. Hardware results cannot be inferred from the simulator.
