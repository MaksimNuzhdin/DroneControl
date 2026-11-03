"""Image-only marker estimation and bounded follow control.

No imports from Gazebo or simulation. Ground truth belongs to evaluators.
"""
from __future__ import annotations
import math
import threading
import time
import sys
import json
import cv2
import numpy as np
import requests
from .domain import ROOT, body_from_camera

sys.path.insert(0,str(ROOT/'third_party/CameraDrone/camera_app'))
from vision import Vision


class MarkerEstimator:
    def __init__(self):
        dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        parameters=cv2.aruco.DetectorParameters()
        # The adaptive-threshold quad can include a dim quiet zone against sky.
        # AprilTag corner extraction resolves the actual black marker border.
        parameters.cornerRefinementMethod=cv2.aruco.CORNER_REFINE_APRILTAG
        self.detector = cv2.aruco.ArucoDetector(dictionary,parameters)
        downward_parameters=cv2.aruco.DetectorParameters()
        downward_parameters.cornerRefinementMethod=cv2.aruco.CORNER_REFINE_SUBPIX
        self.downward_detector=cv2.aruco.ArucoDetector(dictionary,downward_parameters)

    def estimate(self, image, camera, camera_id, marker_id, size_m):
        if not camera['calibrated']:
            return None
        height,width = image.shape[:2]
        hfov=camera.get('hfov_by_camera',{}).get(camera_id,camera['hfov_rad'])
        focal = width/(2*math.tan(hfov/2))
        matrix = np.array([[focal,0,width/2],[0,focal,height/2],[0,0,1]],np.float64)
        corners,ids,_ = self.detector.detectMarkers(image)
        # AprilTag quad extraction can miss a tilted board. The downward camera
        # sees the dark ground rather than a bright sky / dim quiet-zone edge.
        if camera_id=='down' and (ids is None or marker_id not in ids.flatten()):
            corners,ids,_=self.downward_detector.detectMarkers(image)
        if ids is None or list(ids.flatten()).count(marker_id) != 1:
            return None
        index = list(ids.flatten()).index(marker_id)
        points = corners[index].reshape(4,2).astype(np.float64)
        half = size_m/2
        model = np.array([[-half,half,0],[half,half,0],[half,-half,0],[-half,-half,0]],np.float64)
        ok,rvec,tvec = cv2.solvePnP(model,points,matrix,np.array(camera['distortion'],dtype=np.float64),flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok or not np.isfinite(tvec).all() or not np.isfinite(rvec).all() or tvec[2,0] <= 0:
            return None
        projected,_ = cv2.projectPoints(model,rvec,tvec,matrix,np.array(camera['distortion'],dtype=np.float64))
        reprojection = float(np.sqrt(np.mean(np.sum((projected.reshape(4,2)-points)**2,axis=1))))
        side_px = float(min(np.linalg.norm(points[(i+1)%4]-points[i]) for i in range(4)))
        if not math.isfinite(reprojection) or not math.isfinite(side_px) or reprojection > 2 or side_px < 16:
            return None
        rotation = camera['body_from_optical'] if camera_id == 'front' else [[0,-1,0],[1,0,0],[0,0,1]]
        body = body_from_camera(tvec.flatten().tolist(),rotation)
        distance = float(np.linalg.norm(tvec))
        return dict(marker_id=marker_id, body_frd_m=body,distance_m=distance,
                    uncertainty_m=distance*max(.02,2/side_px),reprojection_px=reprojection,
                    center_normalized=[float(points[:,0].mean()/width),float(points[:,1].mean()/height)],
                    camera_offset_body_m=camera.get('body_offsets_m',{}).get(camera_id,[0,0,0]),
                    method='known-size ArUco / solvePnP', camera_id=camera_id)


def follow_velocity(estimate, desired_distance, limits):
    forward,right,down = estimate['body_frd_m']
    offset=estimate.get('camera_offset_body_m',[0,0,0])
    forward,right,down=(value+shift for value,shift in zip((forward,right,down),offset))
    if not all(math.isfinite(v) for v in (forward,right,down,estimate['uncertainty_m'])) or forward <= 0 or estimate['uncertainty_m'] > 1:
        raise ValueError('Target range is not reliable')
    error = forward-desired_distance
    speed = 0 if abs(error)<.3 else max(-limits['horizontal_mps'],min(limits['horizontal_mps'],error*.6))
    bearing = math.atan2(right,forward)
    yaw = 0 if abs(bearing)<.025 else max(-limits['yaw_radps'],min(limits['yaw_radps'],bearing*.8))
    # Altitude is maintained by the autopilot, never inferred from exact world pose.
    return speed,0.,0.,yaw


class VisionReader:
    """One bounded polling worker; blocking camera I/O never runs on flight tick."""
    def __init__(self, base_url, profile):
        cv2.setNumThreads(1)
        self.base_url,self.profile = base_url,profile
        self.lock = threading.RLock()
        self.vision = Vision(ROOT/'third_party/CameraDrone/camera_app/models')
        self.marker = MarkerEstimator()
        self.observation = None
        self.analysis = {}
        self.frame = None
        self.status = dict(state='unavailable',error='No camera frame received',age_ms=None)
        self.last_key = None
        self.config_generation = 0
        self.started = False
        self.active = True
        self.thread = threading.Thread(target=self._run,daemon=True,name='companion-vision')
        self.follow_marker_id = 7
        self.follow_marker_size_m = 1.

    def start(self):
        self.started = True
        self.thread.start()

    def configure_profile(self, profile):
        with self.lock:
            self.profile = profile
            self.config_generation += 1
            self.last_key = None
            self.observation = None
            self.vision.reset_geometry()

    def track(self, roi):
        with self.lock:
            self.vision.track(roi)
            self.observation = None

    def _run(self):
        session = requests.Session()
        while self.active:
            began = time.monotonic()
            with self.lock:
                generation=self.config_generation
            try:
                with session.get(self.base_url+'/api/frame.jpg',timeout=(.3,.4)) as response:
                    response.raise_for_status()
                    metadata = json.loads(response.headers.get('X-Camera-Frame','{}'))
                    key = (metadata.get('source_epoch'),metadata.get('frame_id'),metadata.get('source_generation'))
                    if key == (None,None,None) or key == self.last_key:
                        raise ValueError('No new timestamped camera frame')
                    image = cv2.imdecode(np.frombuffer(response.content,np.uint8),cv2.IMREAD_COLOR)
                    if image is None:
                        raise ValueError('JPEG decode failed')
                    # Both processes run on the same host. This monotonic timestamp is comparable.
                    receive = metadata.get('receive_time')
                    if not isinstance(receive,(float,int)) or receive > began+.1 or began-receive > self.profile['frame_timeout_s']:
                        raise ValueError('Frame is stale or its clock domain is not validated')
                    with self.lock:
                        if generation!=self.config_generation:
                            raise ValueError('Camera configuration changed; in-flight image discarded')
                        if key[0] != (self.last_key or (None,))[0] and self.last_key is not None:
                            self.vision.reset_geometry()
                        analysis = self.vision.process(cv2.resize(image,(640,360)))
                        camera = dict(self.profile['camera'])
                        camera['calibrated'] = camera['calibrated'] and bool(metadata.get('geometry_valid'))
                        camera_id = metadata.get('camera_id','unknown')
                        estimate = self.marker.estimate(image,camera,camera_id,
                            42 if camera_id == 'down' else self.follow_marker_id,
                            1. if camera_id == 'down' else self.follow_marker_size_m)
                        self.observation = dict(frame_id=metadata['frame_id'],source_epoch=key[0],
                            receive_time=receive,camera_id=camera_id,estimate=estimate,
                            clock_domain='process_monotonic',geometry_valid=metadata.get('geometry_valid',False))
                        self.analysis = analysis
                        self.frame = image
                        self.last_key = key
                        self.status = dict(state='fresh',error=None,inference_ms=(time.monotonic()-began)*1000,
                                           camera_id=camera_id,frame_id=metadata['frame_id'],source_epoch=key[0])
            except (requests.RequestException, ValueError, KeyError, cv2.error) as exc:
                with self.lock:
                    self.status.update(error=str(exc))
            time.sleep(max(.01,.1-(time.monotonic()-began)))
        session.close()

    def snapshot(self):
        with self.lock:
            age = time.monotonic()-self.observation['receive_time'] if self.observation else None
            state = 'fresh' if age is not None and age <= self.profile['frame_timeout_s'] else 'stale' if self.observation else 'unavailable'
            return dict(self.status,state=state,age_ms=age*1000 if age is not None else None,
                        observation=self.observation,analysis=self.analysis,
                        follow_config=dict(marker_id=self.follow_marker_id,marker_size_m=self.follow_marker_size_m))

    def close(self):
        self.active = False
        if self.started:
            self.thread.join(timeout=2)
