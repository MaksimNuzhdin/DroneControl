# Remaining acceptance work

This list tracks concrete incomplete work; a working UI and core suite are not substitutes for these checks.

1. Install Gazebo Harmonic/CMake and native Python bindings through the explicit system installer, then build the pinned official plugin. Verify rendering on the host's render device.
2. Launch all three SDF worlds and correct any model/frame/resource issues found by actual Gazebo. Confirm that the attached front/down cameras respond to real aircraft pose and target occlusion. Measure real-time factor rather than inferring it.
3. Complete the real Gazebo/SITL vertical scenario and A01–A08, including stop time, browser-close/disconnect, actual RC mode takeover, waypoint accuracy, contact failures, scene reset and recording under load.
4. Add the quantitative three-seed rendered follow evaluator. Ground truth remains in simulation/evaluation; image/controller code continues to use only pixels and calibrated sensor observations. Measure 8 m follow distance, image centering and visibility over 60 seconds.
5. Implement explicit SIM PLND parameter commissioning/readback against ArduCopter 4.6.3, validated down-camera pose/range, loss at multiple heights and reliable abort. Only then enable precision-landing flight and execute five runs plus loss/abort cases.
6. Complete FC-observed failures for companion kill, MAVLink blackout, GPS/EKF faults and low battery. Confirm actual FC behavior without assuming a dead process can send commands. Add real disk-full/recorder-failure tests while the flight watchdog remains responsive.
7. Run the 10-minute camera/queue measurement and 30-minute mixed rendered soak, save RSS/CPU and command-loop/latency trends, and record the actual background load/reference video profile.
8. Capture actual onboard Gazebo screenshots and a local scenario recording. Current UI screenshots without a rendered feed are development evidence only.
9. Conduct hardware commissioning only as a separate explicitly selected future activity: physical receiver, real camera clocks/calibration, UART/electrical checks, Pi performance and bench tests without propellers.

User-selected keyboard layout is already implemented: W/S altitude, A/D lateral velocity, arrows up/down longitudinal velocity, arrows left/right yaw, Space dead-man. Changing the layout releases authority before new input is accepted.
