import json
import unittest
from collections import deque
from dronecontrol.autopilot import AutopilotLink,M
from dronecontrol.domain import ROOT,Conflict


class Sender:
    def __init__(self):self.sent=[]
    def __getattr__(self,name):
        return lambda *args,**kw:self.sent.append((name,args))


class Wire:
    def __init__(self):self.mav=Sender();self.received=deque()
    def close(self):pass
    def recv_match(self,**kw):return self.received.popleft() if self.received else None
    def push(self,msg,sysid=1,compid=1):
        msg._header.srcSystem=sysid;msg._header.srcComponent=compid;self.received.append(msg)


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.now=100.;self.wire=Wire();self.events=[]
        self.link=AutopilotLink(lambda *a,**kw:self.events.append((a,kw)),clock=lambda:self.now,factory=lambda *a,**kw:self.wire)
        self.profile=json.loads((ROOT/'configs/sim.json').read_text());self.link.connect(self.profile)
        self.heartbeat()

    def heartbeat(self,mode=4,armed=False,sysid=1):
        self.wire.push(M.MAVLink_heartbeat_message(M.MAV_TYPE_QUADROTOR,M.MAV_AUTOPILOT_ARDUPILOTMEGA,
            M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED|(M.MAV_MODE_FLAG_SAFETY_ARMED if armed else 0),mode,M.MAV_STATE_ACTIVE,3),sysid)
        self.link.poll()

    def test_ack_does_not_claim_observed_state(self):
        c=self.link.command('arm')
        self.wire.push(M.MAVLink_command_ack_message(M.MAV_CMD_COMPONENT_ARM_DISARM,M.MAV_RESULT_ACCEPTED))
        self.link.poll();self.assertEqual(self.link.commands[c['command_id']]['state'],'accepted')
        self.heartbeat(armed=True)
        self.assertEqual(self.link.commands[c['command_id']]['state'],'observed')

    def test_rejection_is_terminal_and_recorded(self):
        c=self.link.command('arm')
        self.wire.push(M.MAVLink_command_ack_message(M.MAV_CMD_COMPONENT_ARM_DISARM,M.MAV_RESULT_DENIED))
        self.link.poll();self.assertEqual(self.link.commands[c['command_id']]['state'],'rejected')
        self.assertFalse(self.link.pending)

    def test_blackout_suppresses_wire_io_but_not_exchange_deadlines(self):
        command=self.link.command('arm')
        self.link.upload([dict(command=M.MAV_CMD_NAV_WAYPOINT,latitude_int=123,longitude_int=456,altitude_m=10)])
        self.link.blackout=True;sent=len(self.wire.mav.sent)
        self.now+=21;self.link.poll()
        self.assertEqual(len(self.wire.mav.sent),sent)
        self.assertEqual(self.link.commands[command['command_id']]['state'],'timed_out')
        self.assertEqual(self.link.mission['state'],'failed')
        self.assertFalse(self.link.pending)
        self.assertFalse(self.link.ready())

    def test_wrong_vehicle_and_timeouts(self):
        stamp=self.link.telemetry['heartbeat_at'];self.now+=1;self.heartbeat(armed=True,sysid=2)
        self.assertEqual(self.link.telemetry['heartbeat_at'],stamp)
        self.assertFalse(self.link.telemetry['armed'])
        c=self.link.command('arm');self.now+=10;self.link.poll()
        self.assertEqual(self.link.commands[c['command_id']]['state'],'timed_out')
        with self.assertRaises(Conflict):self.link.command('takeoff',10)

    def test_setpoint_mask_and_frame(self):
        self.assertTrue(self.link.velocity((1,2,0,.1)))
        name,args=self.wire.mav.sent[-1]
        self.assertEqual(name,'set_position_target_local_ned_send')
        self.assertEqual(args[3],M.MAV_FRAME_BODY_NED)
        self.assertEqual(args[4],1479)
        self.assertEqual(args[8:11],(1,2,0))
        self.heartbeat(mode=5)
        self.assertFalse(self.link.velocity((1,0,0,0)))

    def test_disarm_requires_observed_ground(self):
        with self.assertRaises(Conflict):self.link.command('disarm')
        self.link.telemetry['landed']=True
        self.link.command('disarm')

    def test_mission_ack_requires_complete_requests_then_readback(self):
        items=[dict(command=M.MAV_CMD_NAV_WAYPOINT,latitude_int=123,longitude_int=456,altitude_m=10)]
        self.link.upload(items)
        self.wire.push(M.MAVLink_mission_request_int_message(255,191,0))
        self.wire.push(M.MAVLink_mission_ack_message(255,191,M.MAV_MISSION_ACCEPTED))
        self.link.poll();self.assertEqual(self.link.mission['state'],'reading')
        self.wire.push(M.MAVLink_mission_count_message(255,191,1))
        self.wire.push(M.MAVLink_mission_item_int_message(255,191,0,M.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,M.MAV_CMD_NAV_WAYPOINT,0,1,0,0,0,0,123,456,10))
        self.link.poll();self.assertEqual(self.link.mission['state'],'verified')

    def test_mission_mismatch_and_timeout(self):
        self.link.upload([dict(command=16,latitude_int=123,longitude_int=456,altitude_m=10)])
        self.wire.push(M.MAVLink_mission_ack_message(255,191,M.MAV_MISSION_ACCEPTED))
        self.link.poll();self.assertEqual(self.link.mission['state'],'failed')
        self.link.upload([dict(command=16,latitude_int=123,longitude_int=456,altitude_m=10)])
        self.now+=21;self.link.poll();self.assertEqual(self.link.mission['state'],'failed')

    def test_deprecated_request_is_answered_with_integer_coordinates(self):
        item=dict(command=16,latitude_int=-353632610,longitude_int=1491652299,altitude_m=10)
        self.link.upload([item])
        self.wire.push(M.MAVLink_mission_request_message(255,191,0))
        self.link.poll()
        sent=[args for name,args in self.wire.mav.sent if name=='mission_item_int_send']
        self.assertEqual(sent[-1][11:13],(-353632610,1491652299))
        self.assertFalse(any(name=='mission_item_send' for name,args in self.wire.mav.sent))

    def test_mission_retry_budget_is_bounded(self):
        self.link.upload([dict(command=16,latitude_int=123,longitude_int=456,altitude_m=10)])
        for _ in range(6):
            self.now+=1.6;self.link.poll()
        self.assertEqual(self.link.mission['state'],'failed')
        counts=[name for name,args in self.wire.mav.sent if name=='mission_count_send']
        self.assertEqual(len(counts),6)

    def test_nonfinite_local_position_invalidates_navigation(self):
        self.wire.push(M.MAVLink_local_position_ned_message(0,float('nan'),0,0,0,0,0))
        self.link.poll()
        self.assertIsNone(self.link.telemetry['local_ned'])
        self.assertIsNone(self.link.telemetry['local_at'])

    def test_repeated_airborne_takeoff_is_rejected(self):
        self.heartbeat(armed=True)
        self.link.telemetry['landed']=False
        with self.assertRaises(Conflict):self.link.command('takeoff',10)

    def test_reconnect_does_not_keep_old_vehicle_health(self):
        self.link.mission=dict(state='verified',items=[])
        self.link.parameters.start({'PLND_TYPE':1},self.now)
        self.link.parameters.receive('PLND_TYPE',1)
        self.link.telemetry.update(gps_fix=6,ekf_ok=True,gps_at=self.now,ekf_at=self.now,latitude=12,local_ned=[1,2,3])
        self.link.close()
        self.assertEqual(self.link.mission['state'],'failed')
        self.assertEqual(self.link.parameters.state,'unverified')
        for name in ('gps_fix','ekf_ok','gps_at','ekf_at','latitude','local_ned'):
            self.assertIsNone(self.link.telemetry[name])

    def test_parameter_readback_ignores_wrong_vehicle(self):
        self.link.parameters.start({'PLND_TYPE':1},self.now)
        self.wire.push(M.MAVLink_param_value_message(b'PLND_TYPE',1,M.MAV_PARAM_TYPE_REAL32,1,0),sysid=2)
        self.link.poll();self.assertEqual(self.link.parameters.state,'reading')
        self.wire.push(M.MAVLink_param_value_message(b'PLND_TYPE',1,M.MAV_PARAM_TYPE_REAL32,1,0))
        self.link.poll();self.assertEqual(self.link.parameters.state,'verified')
