import json
import tempfile
import time
import unittest
from pathlib import Path
from dronecontrol.companion import Companion
from dronecontrol.autopilot import AutopilotLink,M
from dronecontrol.domain import Conflict
from tests.unit.test_link import Wire


class Reader:
    follow_marker_size_m=1.
    follow_marker_id=7
    def __init__(self):
        self.fresh=True
        self.epoch='camera-epoch-1'
        self.roi=None
    def start(self):pass
    def close(self):pass
    def configure_profile(self,p):pass
    def track(self,roi):self.roi=roi
    def snapshot(self):
        return dict(state='fresh' if self.fresh else 'stale',analysis={},observation=dict(receive_time=time.monotonic(),
            camera_id='front',frame_id=1,source_epoch=self.epoch,geometry_valid=True,
            estimate=dict(body_frd_m=(10,0,0),uncertainty_m=.1)))


class CompanionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.wire=Wire();self.reader=Reader()
        self.service=Companion(Path(self.temp.name),vision=self.reader,
            link_factory=lambda event:AutopilotLink(event,factory=lambda *a,**kw:self.wire))
        self.service.link.connect(self.service.profile)
        self.wire.push(M.MAVLink_heartbeat_message(2,3,129,4,4,3))
        now=time.monotonic()
        self.service.link.telemetry.update(ekf_ok=True,gps_fix=3,position_at=now,local_at=now,gps_at=now,ekf_at=now,
            local_ned=[0,0,-10],altitude_relative_m=10,battery_percent=100,landed=False)
        self.service.link.poll()
        self.service.start()

    def tearDown(self):
        self.service.close();self.temp.cleanup()

    def wait(self,predicate):
        deadline=time.monotonic()+1
        while time.monotonic()<deadline:
            if predicate():return
            time.sleep(.01)
        self.fail('Companion transition did not occur')

    def acquire(self):
        return self.service.submit('lease_acquire',dict(owner='client-1',source='KEYBOARD',confirmed=True))

    def follow(self):
        return self.service.submit('task_start',dict(kind='follow',confirmed=True,request_id='follow-1',distance_m=8))

    def test_task_loss_stops_and_never_resumes_automatically(self):
        task=self.follow();self.assertEqual(task['state'],'RUNNING')
        self.reader.fresh=False
        self.wait(lambda:self.service.snapshot()['task']['state']=='PAUSED')
        self.assertIsNone(self.service.authority.lease)
        self.reader.fresh=True
        self.service.submit('track',{'roi':None})
        self.assertEqual(self.service.snapshot()['task']['state'],'PAUSED')

    def test_camera_epoch_change_revokes_follow(self):
        self.follow()
        self.service.submit('track',{'roi':None})
        self.reader.epoch='new-camera'
        self.wait(lambda:self.service.snapshot()['task']['state']=='PAUSED')
        self.assertIsNone(self.service.authority.lease)

    def test_observed_rc_mode_stops_follow_without_restoring_guided(self):
        self.follow()
        self.wire.push(M.MAVLink_heartbeat_message(2,3,129,5,4,3))
        self.wait(lambda:self.service.snapshot()['task']['state']=='PAUSED')
        self.assertEqual(self.service.link.telemetry['mode'],'LOITER')
        guided=[args for name,args in self.wire.mav.sent if name=='command_long_send' and args[2]==M.MAV_CMD_DO_SET_MODE and args[5]==4]
        self.assertFalse(guided)

    def test_two_client_conflict_and_real_watchdog(self):
        lease=self.acquire()
        with self.assertRaises(Conflict):self.service.submit('lease_acquire',dict(owner='client-2',source='KEYBOARD',confirmed=True))
        self.service.submit('intention',dict(token=lease['token'],generation=lease['generation'],sequence=1,
            intention=dict(frame='BODY_FRD',forward=1,right=0,down=0,yaw_rate=0,deadman=True)))
        self.wait(lambda:self.service.authority.lease is None)
        self.assertEqual(self.service.actual_velocity,(0,0,0,0))
        with self.assertRaises(Conflict):self.service.submit('lease_renew',dict(token=lease['token'],generation=lease['generation'],sequence=2))

    def test_request_id_deduplicates_arm_and_rejects_payload_change(self):
        payload=dict(action='arm',request_id='operator-request',confirmed=True)
        a=self.service.submit('command',payload);b=self.service.submit('command',payload)
        self.assertEqual(a['command_id'],b['command_id'])
        with self.assertRaises(Conflict):self.service.submit('command',dict(payload,action='takeoff',altitude_m=10))
        arms=[args for name,args in self.wire.mav.sent if name=='command_long_send' and args[2]==M.MAV_CMD_COMPONENT_ARM_DISARM]
        self.assertEqual(len(arms),1)

    def test_simulation_reset_cancels_authority_and_profile_change_is_blocked(self):
        self.acquire()
        with self.assertRaises(Conflict):self.service.submit('connect',dict(profile_id='sim-local'))
        self.service.submit('simulation_event',dict(event='pause'))
        self.assertIsNone(self.service.authority.lease)
        self.service.submit('simulation_event',dict(event='resume'))
        self.assertIsNone(self.service.authority.lease)
        self.assertFalse(self.service.sim_paused)

    def test_hw_sim_faults_and_uncommissioned_landing_rejected(self):
        self.service.profile['environment']='HW'
        with self.assertRaises(Conflict):self.service.submit('simulation_event',dict(event='reset'))
        self.service.profile['environment']='SIM'
        with self.assertRaises(Conflict):self.service.submit('task_start',dict(kind='precision_land',confirmed=True,request_id='landing-1'))

    def test_reset_cancels_a_paused_task_and_forbids_resuming_it(self):
        task=self.follow()
        self.service.submit('task_pause',dict(task_id=task['task_id']))
        self.assertEqual(self.service.snapshot()['task']['state'],'PAUSED')
        self.service.submit('simulation_event',dict(event='reset'))
        self.assertEqual(self.service.snapshot()['task']['state'],'CANCELLED')
        self.assertIsNone(self.service.authority.lease)
        with self.assertRaises(Conflict):self.service.submit('task_resume',dict(task_id=task['task_id'],confirmed=True))

    def test_rejected_payload_does_not_consume_sequence(self):
        lease=self.acquire()
        base=dict(token=lease['token'],generation=lease['generation'],sequence=1)
        with self.assertRaises(ValueError):self.service.submit('intention',dict(base,intention=dict(frame='WORLD_ENU',forward=1,right=0,down=0,yaw_rate=0,deadman=True)))
        self.service.submit('lease_renew',base)

    def test_malformed_request_does_not_kill_the_flight_loop(self):
        with self.assertRaises(ValueError):self.service.submit('connect',dict(profile_id=[]))
        with self.assertRaises(ValueError):self.service.submit('mission_upload',dict(points=[42]))
        self.assertIsNone(self.service.last_error)
        self.assertTrue(self.service.link.ready())

    def test_transport_error_does_not_leave_a_running_task_blocking_reconnect(self):
        self.follow()
        def fail(**kwargs):raise OSError('Simulated transport loss')
        self.wire.recv_match=fail
        self.wait(lambda:self.service.snapshot()['task']['state']=='FAILED')
        self.assertIsNone(self.service.authority.lease)
        self.assertIsNone(self.service.link.connection)
