import copy
import json
import time
import unittest
import cv2
import numpy as np
from dronecontrol.camera import GazeboFrames
from dronecontrol.vision import MarkerEstimator,follow_velocity
from dronecontrol.domain import ROOT


class VisionTests(unittest.TestCase):
    def test_down_camera_uses_its_own_wider_calibration(self):
        camera=json.loads((ROOT/'configs/sim.json').read_text())['camera']
        image=np.full((720,1280,3),150,np.uint8)
        marker=cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50),42,80)
        image[480:560,600:680]=cv2.cvtColor(marker,cv2.COLOR_GRAY2BGR)
        pose=MarkerEstimator().estimate(image,camera,'down',42,1.)
        self.assertIsNotNone(pose)
        self.assertAlmostEqual(pose['body_frd_m'][0],-2,delta=.15)
        self.assertAlmostEqual(pose['body_frd_m'][1],0,delta=.05)
        self.assertAlmostEqual(pose['body_frd_m'][2],8,delta=.15)

    def test_rendered_dim_quiet_zone_does_not_bias_metric_range(self):
        camera=json.loads((ROOT/'configs/sim.json').read_text())['camera']
        camera['calibrated']=True
        image=cv2.imread(str(ROOT/'tests/fixtures/aruco-lit-board.jpg'))
        pose=MarkerEstimator().estimate(image,camera,'front',7,1.)
        self.assertIsNotNone(pose)
        self.assertGreater(pose['body_frd_m'][0],7.7)
        self.assertLess(pose['body_frd_m'][0],7.9)
    def test_latest_queue_is_one_and_reset_clears_session(self):
        source=GazeboFrames();image=np.zeros((40,60,3),np.uint8)
        for i in range(200):source.publish(image,i/30)
        self.assertEqual(source.status()['queue_size'],1)
        self.assertEqual(source.status()['dropped'],199)
        self.assertIsNotNone(source.read());self.assertIsNone(source.read())
        epoch=source.session;source.publish(image,0)
        self.assertNotEqual(source.session,epoch)
        self.assertEqual(source.frame_id,1)
        source.invalidate_geometry();self.assertFalse(source.geometry_valid)
        source.switch_camera('down');self.assertFalse(source.geometry_valid)

    def test_marker_pose_comes_from_pixels(self):
        camera=json.loads((ROOT/'configs/sim.json').read_text())['camera'];camera['calibrated']=True
        image=np.full((720,1280,3),255,np.uint8)
        marker=cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50),7,160)
        image[280:440,560:720]=cv2.cvtColor(marker,cv2.COLOR_GRAY2BGR)
        estimator=MarkerEstimator();pose=estimator.estimate(image,camera,'front',7,1.)
        self.assertIsNotNone(pose)
        expected=(1280/(2*np.tan(camera['hfov_rad']/2)))/159
        self.assertAlmostEqual(pose['distance_m'],expected,delta=.1)
        self.assertLess(abs(pose['body_frd_m'][1]),.02)
        self.assertIsNone(estimator.estimate(image,camera,'front',42,1.))
        camera['calibrated']=False
        self.assertIsNone(estimator.estimate(image,camera,'front',7,1.))

    def test_follow_is_bounded_and_ambiguous_range_is_refused(self):
        limits=json.loads((ROOT/'configs/sim.json').read_text())['limits']
        pose=dict(body_frd_m=(30,4,0),uncertainty_m=.1)
        velocity=follow_velocity(pose,8,limits)
        self.assertLessEqual(abs(velocity[0]),2)
        self.assertLessEqual(abs(velocity[3]),limits['yaw_radps'])
        self.assertEqual(velocity[2],0)
        pose['uncertainty_m']=2
        with self.assertRaises(ValueError):follow_velocity(pose,8,limits)
