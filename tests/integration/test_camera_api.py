"""Actual HTTP proxy and camera pipeline with injected frames, not Gazebo acceptance."""
import json
import secrets
import tempfile
import threading
import time
import unittest
from pathlib import Path
import cv2
import numpy as np
import requests
from werkzeug.serving import make_server
from dronecontrol.api import create_ground_app,create_companion_app
from dronecontrol.companion import Companion
from tests.integration.test_companion import Reader


class CameraApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.token=secrets.token_hex(24)
        cls.companion=Companion(Path(cls.temp.name)/'companion',vision=Reader());cls.companion.start()
        cls.private=create_companion_app(cls.companion,cls.token)
        cls.server=make_server('127.0.0.1',0,cls.private,threaded=True)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.app=create_ground_app(Path(cls.temp.name)/'ground',f'http://127.0.0.1:{cls.server.server_port}',cls.token,start_camera=False)
        cls.client=cls.app.test_client();cls.frames=cls.app.extensions['gazebo_frames']
        cls.manager=cls.app.extensions['camera_manager']
        cls.headers={'X-Camera-Client':'1','X-DroneControl-Client':'1'}

    @classmethod
    def tearDownClass(cls):
        cls.app.extensions['virtual_rc'].close();cls.frames.close();cls.manager.close();cls.server.shutdown();cls.server.server_close();cls.companion.close();cls.temp.cleanup()

    def test_01_missing_external_frames_do_not_starve_http_or_fabricate_video(self):
        before=self.manager.offline.last_frame_at
        began=time.monotonic();response=self.client.get('/api/status')
        self.assertEqual(response.status_code,200)
        self.assertLess(time.monotonic()-began,.5)
        value=response.get_json();self.assertEqual(value['source']['kind'],'gazebo');self.assertFalse(value['hardware'])
        self.assertEqual(self.manager.offline.last_frame_at,before)

    def test_02_actual_jpeg_has_metadata_for_that_preview_frame(self):
        image=np.full((720,1280,3),110,np.uint8);cv2.rectangle(image,(200,200),(400,400),(0,255,0),-1)
        self.frames.publish(image,12.5)
        deadline=time.monotonic()+2
        while self.manager.offline.jpeg is None and time.monotonic()<deadline:time.sleep(.01)
        response=self.client.get('/api/frame.jpg')
        self.assertEqual(response.status_code,200)
        meta=json.loads(response.headers['X-Camera-Frame'])
        self.assertEqual(meta['frame_id'],1);self.assertEqual(meta['capture_time'],12.5)
        self.assertEqual(meta['clock_domain'],'simulation')
        decoded=cv2.imdecode(np.frombuffer(response.data,np.uint8),cv2.IMREAD_COLOR)
        self.assertEqual(decoded.shape,(720,1280,3))
        stamp=self.manager.offline.last_frame_at
        time.sleep(.06)
        self.assertEqual(self.manager.offline.last_frame_at,stamp,'A stalled source must not refresh old-frame timestamps')

    def test_03_no_companion_token_in_state_or_exports(self):
        for path in ('/api/v1/drone/state','/api/v1/drone/profiles','/api/v1/drone/diagnostics'):
            response=self.client.get(path);self.assertEqual(response.status_code,200)
            self.assertNotIn(self.token,response.get_data(as_text=True))
        self.assertEqual(self.private.test_client().get('/state').status_code,401)

    def test_04_cross_origin_csrf_and_nonfinite_payloads(self):
        for extra in ({'Origin':'https://evil.example'},{'Sec-Fetch-Site':'cross-site'}):
            response=self.client.post('/api/v1/drone/disconnect',json={},headers={**self.headers,**extra})
            self.assertEqual(response.status_code,403)
        self.assertEqual(self.client.post('/api/v1/drone/disconnect',json={},headers={'X-Camera-Client':'1'}).status_code,403)
        response=self.client.post('/api/v1/drone/commands',data='{"action":"takeoff","altitude_m":NaN}',content_type='application/json',headers=self.headers)
        self.assertEqual(response.status_code,400)

    def test_05_replay_reads_only_and_rejects_traversal(self):
        session=self.companion.journal.session
        response=self.client.get('/api/v1/drone/sessions/'+session)
        self.assertEqual(response.status_code,200)
        self.assertIsNone(self.companion.link.connection)
        self.assertEqual(self.client.get('/api/v1/drone/sessions/not-a-session').status_code,400)

    def test_06_camera_source_change_revokes_old_geometry(self):
        response=self.client.post('/api/settings',json={'zoom':2},headers=self.headers)
        self.assertEqual(response.status_code,200,response.get_data(as_text=True))
        self.assertFalse(self.frames.geometry_valid)
        self.assertIsNone(self.manager.offline.jpeg)
        response=self.client.get('/api/v1/drone/health')
        self.assertFalse(response.get_json()['gazebo_camera']['geometry_valid'])

    def test_07_dns_rebinding_host_rejected(self):
        self.assertEqual(self.client.get('/api/v1/drone/state',headers={'Host':'evil.example'}).status_code,403)

    def test_08_simulator_status_has_independent_camera_health(self):
        response=self.client.get('/api/v1/sim/status')
        self.assertEqual(response.status_code,200,response.get_data(as_text=True))
        self.assertIn('processes',response.get_json())
        self.assertIn('camera',response.get_json())

    def test_09_sim_description_does_not_probe_inactive_hardware(self):
        from unittest.mock import patch
        with patch('socket.getaddrinfo',side_effect=AssertionError('SIM must not resolve inactive Pi')):
            description=self.manager.describe()
        self.assertEqual(description['mode'],'gazebo')
        self.assertIsNone(description['ground_ip'])

    def test_10_event_cursor_from_old_session_does_not_hide_new_events(self):
        response=self.client.get('/api/v1/drone/events?after=999999',buffered=False)
        try:
            chunks=iter(response.response)
            self.assertIn(b'event: snapshot',next(chunks))
            self.assertIn(b'event: startup',next(chunks))
        finally:response.close()
