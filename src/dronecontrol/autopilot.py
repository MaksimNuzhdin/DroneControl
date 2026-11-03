"""MAVLink transport, ACK lifecycle and verified mission exchange.

Only the companion thread calls this module. There is no flight loop in HTTP.
"""
from __future__ import annotations
import collections
import math
import os
import time
import uuid
os.environ.setdefault('MAVLINK20', '1')
from pymavlink import mavutil
from .domain import Conflict
from .parameters import ParameterReadback
from .sim_faults import SimulationFaults

M = mavutil.mavlink
MODES = {'STABILIZE': 0, 'ALT_HOLD': 2, 'AUTO': 3, 'GUIDED': 4, 'LOITER': 5, 'RTL': 6, 'LAND': 9, 'BRAKE': 17}


class AutopilotLink:
    def __init__(self, event, clock=time.monotonic, factory=mavutil.mavlink_connection):
        self.event, self.clock, self.factory = event, clock, factory
        self.connection = None
        self.profile = None
        self.commands = collections.OrderedDict()
        self.pending = {}
        self.mission = None
        self.parameters = ParameterReadback()
        self.faults=SimulationFaults()
        self.blackout=False
        self.last_heartbeat_sent = 0
        self.last_home_request = 0
        self.telemetry = dict(connected=False, heartbeat_at=None, position_at=None, local_at=None,
                              mode='UNKNOWN', armed=False, landed=None, gps_fix=None, gps_raw_position=None, ekf_ok=None,gps_at=None,ekf_at=None,
                              battery_percent=None, voltage_v=None, home=None, latitude=None, longitude=None,
                              altitude_relative_m=None, altitude_amsl_m=None, velocity_ned=None,
                              local_ned=None, heading_rad=None, prearm_messages=[])

    def connect(self, profile):
        changed=self.profile and (self.profile['endpoint'],self.profile['environment'])!=(profile['endpoint'],profile['environment'])
        self.close()
        if changed:self.faults.reset()
        self.profile = profile
        self.connection = self.factory(profile['endpoint'], baud=profile['baudrate'],
                                       source_system=profile['source_sysid'], source_component=profile['source_compid'],
                                       autoreconnect=True, robust_parsing=True)
        self.event('link', message='Transport opened; waiting for the selected autopilot heartbeat')

    @property
    def target(self):
        return self.profile['vehicle_sysid'], self.profile['vehicle_compid']

    def close(self):
        self.blackout=False
        self.faults.cancel_exchange()
        self.parameters.reset()
        if self.connection:
            self.connection.close()
        self.connection = None
        for command in self.commands.values():
            if command['state'] in ('pending', 'accepted'):
                command.update(state='timed_out', reason='Transport disconnected')
        self.pending.clear()
        if self.mission:
            self.mission.update(state='failed', reason='Transport disconnected')
        self.telemetry.update(connected=False, heartbeat_at=None, position_at=None, local_at=None,
                              mode='UNKNOWN', armed=False, landed=None, local_ned=None,home=None,gps_fix=None,gps_raw_position=None,ekf_ok=None,gps_at=None,ekf_at=None,
                              battery_percent=None,voltage_v=None,latitude=None,longitude=None,altitude_relative_m=None,altitude_amsl_m=None,
                              velocity_ned=None,heading_rad=None,prearm_messages=[],rangefinder_m=None,rangefinder_at=None)
        self.telemetry.pop('mission_item_reached',None)
        self.telemetry.pop('mission_current',None)

    def ready(self):
        stamp = self.telemetry['heartbeat_at']
        return bool(not self.blackout and self.connection and stamp is not None and self.clock()-stamp < self.profile['telemetry_timeout_s'])

    def command(self, action, altitude=None, identifier=None):
        if not self.ready():
            raise Conflict('Fresh selected-autopilot heartbeat required')
        mapping = {'arm':(M.MAV_CMD_COMPONENT_ARM_DISARM, [1]),
                   'disarm':(M.MAV_CMD_COMPONENT_ARM_DISARM, [0]),
                   'takeoff':(M.MAV_CMD_NAV_TAKEOFF, [0,0,0,0,0,0,altitude]),
                   'hold':(M.MAV_CMD_DO_SET_MODE, [M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, MODES['BRAKE']]),
                   'guided':(M.MAV_CMD_DO_SET_MODE, [M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, MODES['GUIDED']]),
                   'land':(M.MAV_CMD_DO_SET_MODE, [M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, MODES['LAND']]),
                   'rtl':(M.MAV_CMD_DO_SET_MODE, [M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, MODES['RTL']]),
                   'mission_start':(M.MAV_CMD_DO_SET_MODE, [M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, MODES['AUTO']])}
        if action not in mapping:
            raise ValueError('Unknown command')
        code, params = mapping[action]
        if code in self.pending:
            raise Conflict('A command with the same MAVLink command ID is pending')
        if action == 'disarm' and self.telemetry['landed'] is not True:
            raise Conflict('Disarm requires observed ON_GROUND')
        if action == 'takeoff' and (not self.telemetry['armed'] or self.telemetry['mode'] != 'GUIDED' or self.telemetry['landed'] is not True):
            raise Conflict('Takeoff requires observed armed GUIDED mode and ON_GROUND')
        if action in ('rtl', 'mission_start') and (self.telemetry['gps_fix'] or 0) < 3:
            raise Conflict('Navigation is unavailable')
        identifier = identifier or uuid.uuid4().hex
        value = dict(command_id=identifier, action=action, state='pending', reason='Sent; awaiting ACK and observed state',
                     requested_at=self.clock(), deadline=self.clock()+(40 if action == 'takeoff' else 8),
                     mav_command=code, altitude_m=altitude, ack=None)
        self.commands[identifier] = value
        self.pending[code] = identifier
        params = params+[0]*(7-len(params))
        self.connection.mav.command_long_send(*self.target, code, 0, *params)
        self.event('command', command=dict(value))
        self._prune()
        return dict(value)

    def _prune(self):
        while len(self.commands) > 256:
            removable = next((k for k,v in self.commands.items() if v['state'] not in ('pending','accepted')), None)
            if removable is None:
                break
            del self.commands[removable]

    def velocity(self, velocity):
        if not self.ready() or self.telemetry['mode'] != 'GUIDED':
            return False
        # Ignore position, acceleration and yaw. Velocity XYZ and yaw rate are active.
        mask = 1|2|4|64|128|256|1024
        self.connection.mav.set_position_target_local_ned_send(
            int(self.clock()*1000) & 0xffffffff, *self.target, M.MAV_FRAME_BODY_NED, mask,
            0,0,0, *velocity[:3], 0,0,0, 0,velocity[3])
        return True

    def goto(self, north, east, down):
        if not self.ready() or self.telemetry['mode'] != 'GUIDED':
            raise Conflict('Goto requires fresh GUIDED mode')
        mask = 8|16|32|64|128|256|1024|2048
        self.connection.mav.set_position_target_local_ned_send(
            int(self.clock()*1000) & 0xffffffff, *self.target, M.MAV_FRAME_LOCAL_NED, mask,
            north,east,down, 0,0,0, 0,0,0, 0,0)

    def landing_target(self, body, distance):
        if not self.ready():
            return
        self.connection.mav.landing_target_send(int(self.clock()*1e6),0,M.MAV_FRAME_BODY_FRD,
            0,0,distance,0,0,body[0],body[1],body[2],[1,0,0,0],M.LANDING_TARGET_TYPE_VISION_FIDUCIAL,1)

    def upload(self, items):
        if not self.ready():
            raise Conflict('Fresh telemetry required')
        if self.telemetry['armed']:
            raise Conflict('Upload missions while disarmed')
        if self.mission and self.mission['state'] in ('uploading','reading'):
            raise Conflict('A mission exchange is already active')
        self.telemetry.pop('mission_item_reached',None)
        self.telemetry.pop('mission_current',None)
        self.mission = dict(mission_id=uuid.uuid4().hex, state='uploading', items=items,
                            received={}, requested=[], deadline=self.clock()+20, retry_at=self.clock()+1.5,retries=0,waiting=('count',None),reason='Awaiting item requests')
        self.connection.mav.mission_count_send(*self.target, len(items), M.MAV_MISSION_TYPE_MISSION)
        return self.mission_status()

    def mission_status(self):
        if not self.mission:
            return None
        return {k:v for k,v in self.mission.items() if k not in ('received','deadline','retry_at','waiting')}

    def _send_mission_item(self,index):
        item=self.mission['items'][index]
        frame=item.get('frame',M.MAV_FRAME_GLOBAL_RELATIVE_ALT)
        frame={M.MAV_FRAME_GLOBAL_INT:M.MAV_FRAME_GLOBAL,M.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT:M.MAV_FRAME_GLOBAL_RELATIVE_ALT}.get(frame,frame)
        self.connection.mav.mission_item_int_send(*self.target,index,frame,item['command'],int(index==0),1,
            item.get('hold_s',0),0,0,0,item['latitude_int'],item['longitude_int'],item['altitude_m'],M.MAV_MISSION_TYPE_MISSION)

    def _retry_mission(self,now):
        mission=self.mission
        if not mission or mission['state'] not in ('uploading','reading') or now<mission['retry_at']:
            return
        if mission['retries']>=5:
            mission.update(state='failed',reason='Mission retry budget exhausted')
            self.connection.mav.mission_ack_send(*self.target,M.MAV_MISSION_OPERATION_CANCELLED,M.MAV_MISSION_TYPE_MISSION)
            self.event('mission',mission=self.mission_status())
            return
        mission['retries']+=1
        kind,index=mission['waiting']
        if kind=='count':self.connection.mav.mission_count_send(*self.target,len(mission['items']),M.MAV_MISSION_TYPE_MISSION)
        elif kind=='item':self._send_mission_item(index)
        elif kind=='list':self.connection.mav.mission_request_list_send(*self.target,M.MAV_MISSION_TYPE_MISSION)
        elif kind=='request':self.connection.mav.mission_request_int_send(*self.target,index,M.MAV_MISSION_TYPE_MISSION)
        mission['retry_at']=now+(.25 if kind in ('item','request') else 1.5)

    def _mission_message(self, msg):
        mission = self.mission
        if not mission or mission['state'] not in ('uploading','reading'):
            return
        kind = msg.get_type()
        if getattr(msg, 'mission_type', 0) != M.MAV_MISSION_TYPE_MISSION:
            return
        if kind in ('MISSION_REQUEST_INT','MISSION_REQUEST') and mission['state'] == 'uploading':
            index = msg.seq
            if not 0 <= index < len(mission['items']):
                mission.update(state='failed',reason='Autopilot requested an invalid item')
                return
            # The current protocol specifies ITEM_INT even for deprecated REQUEST.
            self._send_mission_item(index)
            mission.update(waiting=('item',index),retry_at=self.clock()+.25,retries=0)
            if index not in mission['requested']:
                mission['requested'].append(index)
        elif kind == 'MISSION_ACK' and mission['state'] == 'uploading':
            if msg.type != M.MAV_MISSION_ACCEPTED or len(mission['requested']) != len(mission['items']):
                mission.update(state='failed',reason=f'Mission rejected or incomplete: {msg.type}')
            else:
                mission.update(state='reading',reason='Upload ACK received; verifying readback', deadline=self.clock()+20,waiting=('list',None),retry_at=self.clock()+1.5,retries=0)
                self.connection.mav.mission_request_list_send(*self.target, M.MAV_MISSION_TYPE_MISSION)
        elif kind == 'MISSION_COUNT' and mission['state'] == 'reading':
            if msg.count != len(mission['items']):
                mission.update(state='failed',reason='Mission readback count mismatch')
            else:
                self.connection.mav.mission_request_int_send(*self.target,0,M.MAV_MISSION_TYPE_MISSION)
                mission.update(waiting=('request',0),retry_at=self.clock()+.25,retries=0)
        elif kind == 'MISSION_ITEM_INT' and mission['state'] == 'reading':
            if not 0 <= msg.seq < len(mission['items']):
                mission.update(state='failed',reason='Readback sequence mismatch')
                return
            expected = mission['items'][msg.seq]
            frames=(M.MAV_FRAME_GLOBAL_INT,M.MAV_FRAME_GLOBAL) if expected.get('frame')==M.MAV_FRAME_GLOBAL_INT else (M.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,M.MAV_FRAME_GLOBAL_RELATIVE_ALT)
            if msg.command != expected['command'] or msg.frame not in frames or abs(msg.x-expected['latitude_int']) > 1 or abs(msg.y-expected['longitude_int']) > 1 or abs(msg.z-expected['altitude_m']) > .01:
                mission.update(state='failed',reason=f'Mission item {msg.seq} readback mismatch: frame={msg.frame}, command={msg.command}, position=({msg.x},{msg.y},{msg.z})')
                return
            mission['received'][msg.seq] = True
            missing = [i for i in range(len(mission['items'])) if i not in mission['received']]
            if missing:
                self.connection.mav.mission_request_int_send(*self.target,missing[0],M.MAV_MISSION_TYPE_MISSION)
                mission.update(waiting=('request',missing[0]),retry_at=self.clock()+.25,retries=0)
            else:
                self.connection.mav.mission_ack_send(*self.target,M.MAV_MISSION_ACCEPTED,M.MAV_MISSION_TYPE_MISSION)
                mission.update(state='verified',reason='Every mission item verified by readback')
                self.event('mission', mission=self.mission_status())

    def poll(self):
        if not self.connection:
            return
        if self.blackout:
            self.telemetry['connected']=False
            self._expire_exchanges(self.clock())
            return
        now = self.clock()
        if now-self.last_heartbeat_sent >= 1:
            self.connection.mav.heartbeat_send(M.MAV_TYPE_GCS,M.MAV_AUTOPILOT_INVALID,0,0,M.MAV_STATE_ACTIVE)
            self.last_heartbeat_sent = now
        # Bound parser work per tick even on a flooded transport.
        for _ in range(300):
            msg = self.connection.recv_match(blocking=False)
            if msg is None:
                break
            if msg.get_srcSystem() != self.profile['vehicle_sysid'] or msg.get_srcComponent() != self.profile['vehicle_compid']:
                continue
            kind = msg.get_type()
            t = self.telemetry
            if kind == 'HEARTBEAT' and msg.autopilot == M.MAV_AUTOPILOT_ARDUPILOTMEGA:
                first = not t['connected']
                t.update(connected=True,heartbeat_at=now,armed=bool(msg.base_mode & M.MAV_MODE_FLAG_SAFETY_ARMED),
                         mode=mavutil.mode_string_v10(msg))
                if first:
                    for message_id, interval in [(M.MAVLINK_MSG_ID_GLOBAL_POSITION_INT,100000),
                                                 (M.MAVLINK_MSG_ID_LOCAL_POSITION_NED,100000),
                                                 (M.MAVLINK_MSG_ID_EXTENDED_SYS_STATE,200000),
                                                 (M.MAVLINK_MSG_ID_SYS_STATUS,500000),
                                                 (M.MAVLINK_MSG_ID_GPS_RAW_INT,500000),
                                                 (M.MAVLINK_MSG_ID_EKF_STATUS_REPORT,500000),
                                                 (M.MAVLINK_MSG_ID_DISTANCE_SENSOR,100000),
                                                 (M.MAVLINK_MSG_ID_MISSION_CURRENT,200000)]:
                        self.connection.mav.command_long_send(*self.target,M.MAV_CMD_SET_MESSAGE_INTERVAL,0,message_id,interval,0,0,0,0,0)
                    self.event('link',message='Selected ArduPilot heartbeat discovered; telemetry requested')
            elif kind == 'GLOBAL_POSITION_INT':
                t.update(latitude=msg.lat/1e7,longitude=msg.lon/1e7,altitude_relative_m=msg.relative_alt/1000,
                         altitude_amsl_m=msg.alt/1000,velocity_ned=[msg.vx/100,msg.vy/100,msg.vz/100],
                         heading_rad=math.radians(msg.hdg/100) if msg.hdg != 65535 else None,position_at=now)
            elif kind == 'HOME_POSITION':
                t['home']=dict(latitude=msg.latitude/1e7,longitude=msg.longitude/1e7,altitude_amsl_m=msg.altitude/1000)
            elif kind == 'PARAM_VALUE':
                name=msg.param_id.decode('ascii') if isinstance(msg.param_id,bytes) else msg.param_id
                self.parameters.receive(name.rstrip('\x00'),msg.param_value)
                self.faults.receive(name.rstrip('\x00'),msg.param_value,msg.param_type,now)
            elif kind == 'DISTANCE_SENSOR' and msg.orientation==25:
                if msg.min_distance<=msg.current_distance<=msg.max_distance:
                    t.update(rangefinder_m=msg.current_distance/100,rangefinder_at=now)
            elif kind == 'LOCAL_POSITION_NED':
                if all(math.isfinite(value) for value in (msg.x,msg.y,msg.z)):
                    t.update(local_ned=[msg.x,msg.y,msg.z],local_at=now)
                else:
                    t.update(local_ned=None,local_at=None)
            elif kind == 'EXTENDED_SYS_STATE':
                t['landed'] = True if msg.landed_state == M.MAV_LANDED_STATE_ON_GROUND else False if msg.landed_state in (M.MAV_LANDED_STATE_IN_AIR,M.MAV_LANDED_STATE_TAKEOFF,M.MAV_LANDED_STATE_LANDING) else None
            elif kind == 'SYS_STATUS':
                t.update(battery_percent=msg.battery_remaining if msg.battery_remaining >= 0 else None,
                         voltage_v=msg.voltage_battery/1000 if msg.voltage_battery != 65535 else None)
            elif kind == 'GPS_RAW_INT':
                t['gps_fix'] = msg.fix_type
                t['gps_at'] = now
                t['gps_raw_position'] = dict(latitude=msg.lat/1e7,longitude=msg.lon/1e7,altitude_amsl_m=msg.alt/1000)
            elif kind == 'EKF_STATUS_REPORT':
                # ATTITUDE, HORIZ_VEL, VERT_VEL, POS_HORIZ_ABS and POS_VERT_ABS; reject uninitialised EKF.
                t['ekf_at'] = now
                t['ekf_ok'] = (msg.flags & (1|2|4|16|32)) == (1|2|4|16|32) and not bool(msg.flags & 1024)
            elif kind == 'STATUSTEXT':
                text = msg.text.rstrip('\x00')
                t['prearm_messages'] = (t['prearm_messages']+[text])[-10:]
                self.event('autopilot',message=text,severity=msg.severity)
            elif kind == 'COMMAND_ACK':
                identifier = self.pending.get(msg.command)
                if identifier:
                    value = self.commands[identifier]
                    value.update(ack=msg.result,ack_at=now,ack_latency_ms=round((now-value['requested_at'])*1000,1))
                    if msg.result in (M.MAV_RESULT_ACCEPTED,M.MAV_RESULT_IN_PROGRESS):
                        value.update(state='accepted',reason='ACK received; awaiting telemetry confirmation')
                    else:
                        value.update(state='rejected',reason=f'Autopilot rejected command: MAV_RESULT {msg.result}')
                        del self.pending[msg.command]
                    self.event('command',command=dict(value))
            elif kind == 'MISSION_ITEM_REACHED':
                self.telemetry['mission_item_reached'] = msg.seq
                self.event('mission_item_reached',sequence_index=msg.seq)
            elif kind == 'MISSION_CURRENT':
                self.telemetry['mission_current'] = msg.seq
            self._mission_message(msg)
        if self.ready() and self.telemetry['ekf_ok'] and not self.telemetry['home'] and now-self.last_home_request>2:
            self.connection.mav.command_long_send(*self.target,M.MAV_CMD_REQUEST_MESSAGE,0,M.MAVLINK_MSG_ID_HOME_POSITION,0,0,0,0,0,0)
            self.last_home_request=now
        for code, identifier in list(self.pending.items()):
            value = self.commands[identifier]
            action, t = value['action'], self.telemetry
            observed = ((action == 'arm' and t['armed']) or (action == 'disarm' and not t['armed'] and t['landed'] is True) or
                        (action == 'takeoff' and t['altitude_relative_m'] is not None and t['altitude_relative_m'] >= value['altitude_m']-.5) or
                        (action in ('land','rtl','hold','guided','mission_start') and t['mode'] == {'land':'LAND','rtl':'RTL','hold':'BRAKE','guided':'GUIDED','mission_start':'AUTO'}[action]))
            if observed and self.ready() and value['ack'] == M.MAV_RESULT_ACCEPTED:
                value.update(state='observed',reason='ACK and vehicle telemetry confirmed the requested state')
                del self.pending[code]
                self.event('command',command=dict(value))
        self._expire_exchanges(now)
        self._retry_mission(now)
        self.parameters.tick(now,self.connection.mav,self.target)
        self.faults.tick(now,self.connection.mav,self.target)
        if not self.ready():
            self.telemetry['connected'] = False

    def _expire_exchanges(self,now):
        # Wall-clock deadlines continue even when an injected link fault blocks
        # all wire I/O. Expiry itself never transmits or revives authority.
        for code,identifier in list(self.pending.items()):
            value=self.commands[identifier]
            if now>value['deadline']:
                value.update(state='timed_out',reason='No ACK and observed state before deadline')
                del self.pending[code]
                self.event('command',command=dict(value))
        if self.mission and self.mission['state'] in ('uploading','reading') and now>self.mission['deadline']:
            self.mission.update(state='failed',reason='Mission protocol timeout; explicit retry required')
            self.event('mission',mission=self.mission_status())

    def snapshot(self):
        result = dict(self.telemetry)
        now = self.clock()
        result['heartbeat_age_ms'] = round((now-result['heartbeat_at'])*1000) if result['heartbeat_at'] is not None else None
        result['position_age_ms'] = round((now-result['position_at'])*1000) if result['position_at'] is not None else None
        result['gps_age_ms'] = round((now-result['gps_at'])*1000) if result['gps_at'] is not None else None
        result['ekf_age_ms'] = round((now-result['ekf_at'])*1000) if result['ekf_at'] is not None else None
        result['local_age_ms'] = round((now-result['local_at'])*1000) if result['local_at'] is not None else None
        return result
