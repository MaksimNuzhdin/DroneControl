import copy
import json
import math
import unittest
from dronecontrol.domain import ROOT,validate_profile,enu_to_ned,ned_to_enu,enu_to_geo,geo_to_enu,body_from_camera,bounded_velocity


class DomainTests(unittest.TestCase):
    def setUp(self):self.profile=json.loads((ROOT/'configs/sim.json').read_text())

    def test_coordinate_roundtrip_and_signs(self):
        self.assertEqual(enu_to_ned((1,2,3)),(2,1,-3))
        self.assertEqual(ned_to_enu(enu_to_ned((3,-7,9))),(3,-7,9))
        self.assertEqual(body_from_camera((1,2,3),self.profile['camera']['body_from_optical']),(3,1,2))

    def test_geographic_roundtrip(self):
        lat,lon,alt=enu_to_geo(23,-17,10,self.profile['origin'])
        for actual,expected in zip(geo_to_enu(lat,lon,alt,self.profile['origin']),(23,-17,10)):
            self.assertAlmostEqual(actual,expected,places=5)

    def test_profile_rejects_nonfinite_unknown_secrets_and_broadcast(self):
        for key,value in [('version',True),('endpoint','udpin:0.0.0.0:14550'),('endpoint','udpin:10.0.0.5:14550'),('endpoint','/dev/ttyUSB0'),('vehicle_sysid',True),('name',''),('token','secret')]:
            with self.subTest(key=key,value=value):
                profile=copy.deepcopy(self.profile);profile[key]=value
                with self.assertRaises(ValueError):validate_profile(profile)
        self.profile['limits']['radius_m']=float('nan')
        with self.assertRaises(ValueError):validate_profile(self.profile)

    def test_camera_rotation_rejects_reflection(self):
        self.profile['camera']['body_from_optical']=[[1,0,0],[0,1,0],[0,0,-1]]
        with self.assertRaises(ValueError):validate_profile(self.profile)

    def test_hardware_template_does_not_accept_sim_source(self):
        self.profile['environment']='HW'
        with self.assertRaises(ValueError):validate_profile(self.profile)

    def test_diagonal_speed_is_normalized_and_deadman_stops(self):
        p=dict(frame='BODY_FRD',forward=1,right=1,down=1,yaw_rate=1,deadman=True)
        speed=bounded_velocity(p,self.profile['limits'])
        self.assertAlmostEqual(math.hypot(*speed[:2]),2)
        self.assertEqual(speed[2],1)
        p['deadman']=False
        self.assertEqual(bounded_velocity(p,self.profile['limits']),(0,0,0,0))
        p['frame']='ENU'
        with self.assertRaises(ValueError):bounded_velocity(p,self.profile['limits'])
