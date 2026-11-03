# Rendered vision fixture

`aruco-lit-board.jpg` is an original DroneControl Gazebo front-camera frame from
`gazebo-follow-range-diagnostic`, seed 7, 1280x720, 60-degree HFOV. The black-border
ArUco 4x4_50 marker 7 is 1 m wide, with a white quiet zone. Physical camera range
is about 7.8 m; the FC/vehicle-center standoff is about 8 m.

The white material appears gray under scene lighting against the bright sky.
The default adaptive-threshold detector incorrectly returns a larger quadrilateral
in the quiet zone, underestimating metric range. AprilTag-based corner extraction
in the ArUco detector recovers the black-border corners. This fixture guards that
observed failure without giving the flight controller any world position.

License: MIT, generated from project-owned assets.
