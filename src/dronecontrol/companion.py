"""Companion service. The 20 Hz loop owns every application flight write."""
from __future__ import annotations
import collections
import copy
import hashlib
import json
import math
import queue
import threading
import time
import uuid
from pathlib import Path
from .authority import Authority
from .autopilot import AutopilotLink, M
from .domain import Conflict, ROOT, fields, number, integer, validate_profile, bounded_velocity, enu_to_ned, enu_to_geo
from .journal import Journal
from .vision import VisionReader, follow_velocity


class Companion:
    def __init__(self, directory, camera_url='http://127.0.0.1:8766', link_factory=AutopilotLink, vision=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True,exist_ok=True)
        self.lock = threading.RLock()
        self.journal = Journal(self.directory/'sessions')
        self.profiles_path = self.directory/'profiles.json'
        if self.profiles_path.exists():
            values = json.loads(self.profiles_path.read_text())
            self.profiles = {p['id']:validate_profile(p) for p in values}
        else:
            profile = validate_profile(json.loads((ROOT/'configs/sim.json').read_text()))
            self.profiles = {profile['id']:profile}
        self.profile = copy.deepcopy(self.profiles.get('sim-local',next(iter(self.profiles.values()))))
        # Always boot into SIM without restoring a hardware connection or authority.
        if self.profile['environment'] != 'SIM':
            self.profile = validate_profile(json.loads((ROOT/'configs/sim.json').read_text()))
        self.authority = Authority(self.profile['lease_ttl_s'])
        self.link = link_factory(self.journal.add)
        self.vision = vision or VisionReader(camera_url,self.profile)
        self.inbox = queue.Queue(maxsize=128)
        self.requests = collections.OrderedDict()
        self.tasks = collections.OrderedDict()
        self.active_task = None
        self.trail = collections.deque(maxlen=3000)
        self.last_telemetry_log = 0
        self.last_tick = None
        self.loop_hz = 0
        self.active = True
        self.sim_paused = False
        self.last_error = None
        self.actual_velocity = (0.,0.,0.,0.)
        self.last_vision_epoch = None
        self.follow_distance_m = 8.
        self.thread = threading.Thread(target=self._run,daemon=True,name='flight-companion')
        self.journal.add('startup',message='Companion started without a connection, active task or restored lease')

    def start(self):
        self.vision.start()
        self.thread.start()

    def submit(self, operation, payload):
        response = queue.Queue(maxsize=1)
        try:
            self.inbox.put_nowait((operation,payload,response))
        except queue.Full:
            raise Conflict('Companion request queue is full')
        try:
            ok,value = response.get(timeout=.4)
        except queue.Empty:
            raise Conflict('Companion response timeout; query state before retrying')
        if not ok:
            raise value
        return value

    def _save_profiles(self):
        temporary = self.profiles_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(list(self.profiles.values()),indent=2))
        temporary.replace(self.profiles_path)

    def _task_state(self, state, reason):
        if self.active_task:
            self.active_task.update(state=state,reason=reason,updated_at=time.monotonic())
            self.journal.add('task',task=self._public_task(self.active_task))

    @staticmethod
    def _public_task(task):
        return {k:copy.deepcopy(v) for k,v in task.items() if not k.startswith('_')}

    def _stop(self, reason, state='PAUSED', hold=True):
        precision_active=self._task_active() and self.active_task['kind']=='precision_land'
        was_controlled = self.authority.lease is not None
        self.authority.revoke(reason)
        self.actual_velocity = (0.,0.,0.,0.)
        self.link.velocity(self.actual_velocity)
        if self.active_task and self.active_task['state'] in ('VALIDATING','STARTING','RUNNING','CANCELLING'):
            self._task_state(state,reason)
        if hold and self.link.ready() and self.link.telemetry['armed'] and self._navigation_ready() and (self.link.telemetry['mode'] in ('GUIDED','AUTO') or precision_active and self.link.telemetry['mode']=='LAND'):
            self._supersede_mode('Safety stop superseded the pending mode change')
            self.link.command('hold')
        self.journal.add('authority',**self.authority.public())

    def _supersede_mode(self, reason):
        identifier = self.link.pending.pop(M.MAV_CMD_DO_SET_MODE,None)
        if identifier:
            self.link.commands[identifier].update(state='cancelled',reason=reason)

    def _navigation_ready(self):
        t = self.link.snapshot()
        return bool(self.link.ready() and t['position_age_ms'] is not None and t['position_age_ms'] <= self.profile['telemetry_timeout_s']*1000
                    and t['local_age_ms'] is not None and t['local_age_ms'] <= self.profile['telemetry_timeout_s']*1000
                    and t['gps_age_ms'] is not None and t['gps_age_ms'] <= self.profile['telemetry_timeout_s']*1000
                    and t['ekf_age_ms'] is not None and t['ekf_age_ms'] <= self.profile['telemetry_timeout_s']*1000
                    and (t['gps_fix'] or 0) >= 3 and t['ekf_ok'] is True)

    def _movement_ready(self, require_guided=True):
        if self.sim_paused:
            raise Conflict('Simulation is paused; explicit restart required after resume')
        if not self._navigation_ready():
            raise Conflict('Fresh position, 3D GPS and healthy EKF required')
        if require_guided and self.link.telemetry['mode'] != 'GUIDED':
            raise Conflict('Observed GUIDED mode is required')
        battery = self.link.telemetry['battery_percent']
        if battery is not None and battery < 15:
            raise Conflict('Battery is below the task threshold')
        t = self.link.telemetry
        if t['local_ned'] and math.hypot(*t['local_ned'][:2]) > self.profile['limits']['radius_m']:
            raise Conflict('Vehicle is outside the permitted task area')

    def _idempotent(self, operation, payload, execute):
        request_id = payload.get('request_id')
        if not isinstance(request_id,str) or not 1 <= len(request_id) <= 80:
            raise ValueError('A request_id of 1–80 characters is required')
        fingerprint = hashlib.sha256(json.dumps([operation,payload],sort_keys=True).encode()).hexdigest()
        if request_id in self.requests:
            old_fingerprint,result = self.requests[request_id]
            if fingerprint != old_fingerprint:
                raise Conflict('request_id was already used for a different request')
            return copy.deepcopy(result)
        result = execute()
        self.requests[request_id] = (fingerprint,copy.deepcopy(result))
        while len(self.requests) > 256:
            self.requests.popitem(last=False)
        return result

    def _execute(self, operation, p):
        if operation == 'sim_fault':
            fields(p,('kind','enabled','confirmed'))
            if self.profile['environment']!='SIM' or p['confirmed'] is not True or not isinstance(p['enabled'],bool):
                raise Conflict('Sensor and MAVLink faults require explicit SIM confirmation')
            if p['kind']=='journal_full':
                self.journal.inject_full=p['enabled']
                if not p['enabled'] and self.journal.error:
                    self.journal.close()
                    self.journal=Journal(self.directory/'sessions')
                    self.link.event=self.journal.add
                return dict(kind=p['kind'],enabled=self.journal.inject_full,error=self.journal.error)
            if p['kind']=='mavlink_blackout':
                if p['enabled']:
                    self.link.blackout=True
                    self.link.parameters.reset()
                    self.link.faults.cancel_exchange()
                    self._stop('Injected SIM MAVLink blackout; FC owns link-loss response',hold=False)
                else:
                    self.link.connect(self.profile)
                return dict(kind=p['kind'],enabled=self.link.blackout)
            if not self.link.ready():raise Conflict('Fresh FC heartbeat required for parameter fault injection')
            return self.link.faults.start(p['kind'],p['enabled'],time.monotonic())
        if operation == 'landing_commission':
            fields(p,('confirmed',))
            if p['confirmed'] is not True or self.profile['environment']!='SIM':
                raise Conflict('Explicit SIM commissioning is required')
            if self.link.telemetry['armed'] or self.authority.lease or self._task_active() or not self.link.ready():
                raise Conflict('Commission while disarmed, connected and without control authority')
            config=self.profile.get('precision_landing')
            if not config:
                raise Conflict('Select a SIM precision landing profile first')
            self.link.parameters.start(config['parameters'],time.monotonic())
            return self.link.parameters.public()
        if operation == 'connect':
            fields(p,('profile_id',),('confirmed',))
            if self.authority.lease or self._task_active():
                raise Conflict('Stop control and tasks before changing connection')
            if p['profile_id'] not in self.profiles:
                raise ValueError('Unknown profile')
            profile = copy.deepcopy(self.profiles[p['profile_id']])
            if profile['environment'] == 'HW' and p.get('confirmed') is not True:
                raise Conflict('Explicit hardware profile confirmation required')
            self.link.close()
            self.profile = profile
            self.authority.ttl = profile['lease_ttl_s']
            self.authority.revoke('New connection generation')
            self.vision.configure_profile(profile)
            self.link.connect(profile)
            return dict(state='connecting',profile=profile)
        if operation == 'disconnect':
            self._stop('Operator disconnected')
            self.link.close()
            return dict(state='disconnected')
        if operation == 'profile_save':
            profile = validate_profile(p)
            if (self.authority.lease or self.link.connection) and profile['id'] == self.profile['id']:
                raise Conflict('Disconnect before editing the active profile')
            self.profiles[profile['id']] = profile
            self._save_profiles()
            return profile
        if operation == 'profile_delete':
            fields(p,('id',))
            if p['id'] == self.profile['id']:
                raise Conflict('Cannot delete the active profile')
            if p['id'] not in self.profiles:
                raise ValueError('Unknown profile')
            del self.profiles[p['id']]
            self._save_profiles()
            return dict(deleted=True)
        if operation == 'command':
            fields(p,('action','request_id'),('altitude_m','confirmed'))
            def execute():
                action = p['action']
                if action not in ('arm','disarm','takeoff','hold','land','rtl','guided'):
                    raise ValueError('Unsupported operator command')
                if action in ('arm','takeoff','guided') and p.get('confirmed') is not True:
                    raise Conflict('Explicit operator confirmation required')
                if action in ('takeoff','guided','arm'):
                    self._movement_ready(require_guided=action == 'takeoff')
                altitude = None
                if action == 'takeoff':
                    altitude = number(p.get('altitude_m'),'altitude_m',self.profile['limits']['min_altitude_m'],self.profile['limits']['max_altitude_m'])
                if action in ('hold','land','rtl'):
                    self._stop('Operator requested '+action.upper(),state='CANCELLED',hold=False)
                    self._supersede_mode('Operator safety command superseded prior mode request')
                return self.link.command(action,altitude)
            return self._idempotent(operation,p,execute)
        if operation == 'lease_acquire':
            fields(p,('owner','source','confirmed'))
            if p['confirmed'] is not True or p['source'] != 'KEYBOARD':
                raise ValueError('Keyboard control requires explicit confirmation')
            self._movement_ready()
            if self._task_active():
                raise Conflict('Pause or cancel the task before acquiring keyboard control')
            result = self.authority.acquire(p['owner'],'KEYBOARD')
            self.journal.add('authority',**self.authority.public())
            return result
        if operation in ('lease_renew','lease_release','intention'):
            required = ('token','generation','sequence')
            fields(p,required,('intention',) if operation == 'intention' else ())
            velocity = bounded_velocity(p.get('intention'),self.profile['limits']) if operation == 'intention' else None
            lease = self.authority.validate({k:p[k] for k in required})
            if lease['source'] != 'KEYBOARD':
                raise Conflict('Task authority is not controlled by a browser')
            if operation == 'lease_release':
                self._stop('Keyboard control released')
            elif operation == 'intention':
                self._movement_ready()
                self.authority.velocity = velocity
                self.authority.last_intention = time.monotonic()
            return dict(state='accepted',authority=self.authority.public())
        if operation == 'mission_validate':
            fields(p,('points',))
            return dict(valid=True,items=self._mission_items(p['points']),frame='WORLD_ENU',altitude_reference='relative_home')
        if operation == 'mission_upload':
            fields(p,('points',))
            items = self._mission_items(p['points'])
            return self.link.upload(items)
        if operation == 'follow_configure':
            fields(p,('marker_id','marker_size_m','distance_m'))
            if self.authority.lease or self._task_active():
                raise Conflict('Stop control before changing follow geometry')
            marker_id=integer(p['marker_id'],'marker_id',0,49)
            size=number(p['marker_size_m'],'marker_size_m',.1,3)
            distance=number(p['distance_m'],'distance_m',3,min(30,self.profile['limits']['radius_m']/2))
            self.follow_distance_m=distance
            with self.vision.lock:
                self.vision.follow_marker_id=marker_id
                self.vision.follow_marker_size_m=size
                self.vision.observation=None
                self.vision.vision.reset_geometry()
            return dict(marker_id=marker_id,marker_size_m=size,distance_m=distance,state='reacquisition_required')
        if operation == 'track':
            fields(p,('roi',))
            self.vision.track(p['roi'])
            return dict(state='Tracking' if p['roi'] else 'Idle')
        if operation == 'task_start':
            fields(p,('kind','request_id','confirmed'),('altitude_m','east_m','north_m','distance_m','marker_size_m','marker_id'))
            return self._idempotent(operation,p,lambda:self._start_task(p))
        if operation in ('task_pause','task_cancel','task_resume'):
            fields(p,('task_id',),('confirmed',))
            if not self.active_task or self.active_task['task_id'] != p['task_id']:
                raise Conflict('This task is not the current task')
            if operation == 'task_resume':
                if self.active_task['state'] != 'PAUSED' or p.get('confirmed') is not True:
                    raise Conflict('Resume requires a paused task and explicit confirmation')
                old = self.active_task
                request = dict(old['_request'],request_id=uuid.uuid4().hex)
                self._movement_ready(require_guided=request['kind'] not in ('mission','land','return_land','precision_land'))
                return self._start_task(request,task=old)
            self._stop('Task cancelled by operator' if operation=='task_cancel' else 'Task paused by operator',
                       state='CANCELLED' if operation=='task_cancel' else 'PAUSED')
            return self._public_task(self.active_task)
        if operation == 'simulation_event':
            fields(p,('event',))
            if self.profile['environment'] != 'SIM' and p['event'] not in ('camera_changed','geometry_changed'):
                raise Conflict('Simulation controls are disabled for HW profiles')
            if p['event'] not in ('pause','resume','reset','camera_changed','geometry_changed','freeze_video'):
                raise ValueError('Unknown simulation event')
            self.sim_paused = p['event'] == 'pause' if p['event'] in ('pause','resume','reset') else self.sim_paused
            self._stop('Simulation event: '+p['event'],state='CANCELLED' if p['event']=='reset' else 'PAUSED')
            if p['event']=='reset':
                if self.active_task and self.active_task['state']=='PAUSED':
                    self._task_state('CANCELLED','Simulation reset invalidated this task; create a new task')
                self.link.parameters.reset()
                self.link.faults.reset()
                self.link.mission=None
                if self.link.connection:
                    self.link.connect(self.profile)
            self.vision.configure_profile(self.profile)
            return dict(state='accepted')
        raise ValueError('Unknown companion operation')

    def _task_active(self):
        return bool(self.active_task and self.active_task['state'] in ('VALIDATING','STARTING','RUNNING','CANCELLING'))

    def _mission_items(self, points):
        if not isinstance(points,list) or not 1 <= len(points) <= 50:
            raise ValueError('A mission requires 1–50 ENU waypoints')
        if not self._navigation_ready():
            raise Conflict('Fresh navigation required before preparing a mission')
        for point in points:
            fields(point,('east_m','north_m','altitude_m'))
        origin = self.profile['origin']
        observed_home = self.link.telemetry['home']
        if not observed_home:
            raise Conflict('Wait for observed FC HOME_POSITION before preparing a mission')
        home = dict(command=M.MAV_CMD_NAV_WAYPOINT,latitude_int=round(observed_home['latitude']*1e7),
                    longitude_int=round(observed_home['longitude']*1e7),altitude_m=observed_home['altitude_amsl_m'],frame=M.MAV_FRAME_GLOBAL_INT)
        altitude = number(points[0].get('altitude_m'),'altitude_m',self.profile['limits']['min_altitude_m'],self.profile['limits']['max_altitude_m'])
        items = [home,dict(home,command=M.MAV_CMD_NAV_TAKEOFF,altitude_m=altitude,frame=M.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT)]
        for point in points:
            fields(point,('east_m','north_m','altitude_m'))
            east,north,altitude = (number(point[k],k) for k in ('east_m','north_m','altitude_m'))
            if math.hypot(east,north) > self.profile['limits']['radius_m'] or not self.profile['limits']['min_altitude_m'] <= altitude <= self.profile['limits']['max_altitude_m']:
                raise ValueError('Waypoint is outside the configured task envelope')
            lat,lon,_ = enu_to_geo(east,north,altitude,origin)
            items.append(dict(command=M.MAV_CMD_NAV_WAYPOINT,latitude_int=round(lat*1e7),longitude_int=round(lon*1e7),altitude_m=altitude))
        items.append(dict(command=M.MAV_CMD_NAV_RETURN_TO_LAUNCH,latitude_int=0,longitude_int=0,altitude_m=0.,frame=M.MAV_FRAME_GLOBAL_INT))
        return items

    def _start_task(self, p, task=None):
        p=dict(p)
        if p.get('kind')=='follow':
            p.setdefault('distance_m',self.follow_distance_m)
            p.setdefault('marker_id',self.vision.follow_marker_id)
            p.setdefault('marker_size_m',self.vision.follow_marker_size_m)
        kind = p['kind']
        if p['confirmed'] is not True:
            raise Conflict('Explicit task confirmation required')
        if kind not in ('takeoff_hold','goto','mission','land','return_land','follow','precision_land'):
            raise ValueError('Unknown task kind')
        if self.authority.lease or self._task_active():
            raise Conflict('Stop the active control owner before starting a task')
        self._movement_ready(require_guided=kind in ('takeoff_hold','goto','follow','precision_land'))
        if kind in ('follow','precision_land'):
            vision = self.vision.snapshot()
            obs = vision.get('observation')
            expected = 'front' if kind == 'follow' else 'down'
            if vision['state'] != 'fresh' or not obs or not obs['estimate'] or obs['camera_id'] != expected:
                raise Conflict('Fresh calibrated marker pose from the required camera is unavailable')
        if kind == 'follow':
            if not self.link.telemetry['armed'] or self.link.telemetry['landed'] is not False:
                raise Conflict('Follow requires observed airborne armed GUIDED mode')
            number(p.get('distance_m',8),'distance_m',3,min(30,self.profile['limits']['radius_m']/2))
            # Template ROI overlay is separate; metric control is bound to a known fiducial identity.
            number(p.get('marker_size_m',1),'marker_size_m',.1,3)
            integer(p.get('marker_id',7),'marker_id',0,49)
            if p.get('marker_size_m',1) != self.vision.follow_marker_size_m or p.get('marker_id',7) != self.vision.follow_marker_id:
                raise Conflict('Configure and reacquire the same marker before granting follow authority')
        if kind in ('goto','takeoff_hold'):
            number(p.get('altitude_m'),'altitude_m',self.profile['limits']['min_altitude_m'],self.profile['limits']['max_altitude_m'])
        if kind == 'goto':
            east,north = number(p.get('east_m'),'east_m'),number(p.get('north_m'),'north_m')
            if math.hypot(east,north) > self.profile['limits']['radius_m']:
                raise ValueError('Goto lies outside the task boundary')
        if kind == 'mission' and (not self.link.mission or self.link.mission['state'] != 'verified'):
            raise Conflict('Upload and verify a mission first')
        if kind == 'precision_land':
            if self.profile['environment']!='SIM' or not self.profile.get('precision_landing') or self.link.parameters.state!='verified':
                raise Conflict('SIM precision landing requires verified PLND parameter readback')
            if not self.link.telemetry['armed'] or self.link.telemetry['landed'] is not False:
                raise Conflict('Precision landing requires observed airborne armed GUIDED mode')
            if obs['estimate']['uncertainty_m']>.35 or not 3<=obs['estimate']['body_frd_m'][2]<=12:
                raise Conflict('Acquire a reliable down-camera marker pose between 3 and 12 m')
        task = task or dict(task_id=uuid.uuid4().hex,kind=kind,created_at=time.monotonic())
        task.update(state='VALIDATING',reason='Preconditions passed',_request=dict(p),_started=time.monotonic(),_vision_epoch=None,_initial_mode=self.link.telemetry['mode'])
        self.active_task = task
        if kind=='precision_land':
            task.update(phase='ACQUIRING',_last_landing_frame=None,_last_landing_estimate=None)
        self.tasks[task['task_id']] = task
        while len(self.tasks)>128:
            self.tasks.popitem(last=False)
        self._task_state('STARTING','Acquiring task authority')
        self.authority.acquire(task['task_id'],'TASK')
        try:
            if kind == 'takeoff_hold':
                command = self.link.command('takeoff',p['altitude_m'])
                task['_command_id'] = command['command_id']
            elif kind == 'goto':
                north,east,down = enu_to_ned((p['east_m'],p['north_m'],p['altitude_m']))
                self.link.goto(north,east,down)
            elif kind in ('land','return_land','mission'):
                command = self.link.command({'land':'land','return_land':'rtl','mission':'mission_start'}[kind])
                task['_command_id'] = command['command_id']
        except Exception:
            self.authority.revoke('Task failed to start')
            self._task_state('FAILED','Autopilot command could not be submitted')
            raise
        self._task_state('RUNNING','Waiting for observed vehicle progress')
        return self._public_task(task)

    def _task_tick(self, now):
        task = self.active_task
        if not task or task['state'] != 'RUNNING':
            return None
        p,t,kind = task['_request'],self.link.telemetry,task['kind']
        command = self.link.commands.get(task.get('_command_id'))
        if command and command['state'] in ('rejected','timed_out','cancelled'):
            self._stop(command['reason'],state='FAILED')
            return None
        if now-task['_started'] > 600:
            self._stop('Task execution timeout',state='FAILED')
            return None
        if t['armed']:
            task['_seen_armed']=True
        if task.get('_seen_armed') and not t['armed'] and t['landed'] is True and kind not in ('land','return_land','precision_land') and now-task['_started']>3:
            if kind!='mission' or t.get('mission_item_reached',-1)<len(self.link.mission['items'])-2:
                self._stop('Vehicle disarmed before completing the task',state='FAILED',hold=False)
                return None
        complete = False
        if kind == 'takeoff_hold':
            complete = command and command['state']=='observed'
        elif kind == 'goto':
            local = t['local_ned']
            complete = bool(local and math.dist(local,enu_to_ned((p['east_m'],p['north_m'],p['altitude_m']))) <= 1)
        elif kind in ('land','return_land','mission','precision_land'):
            complete = t['landed'] is True and not t['armed'] and now-task['_started']>3
            if kind == 'mission':
                complete = complete and t.get('mission_item_reached',-1) >= len(self.link.mission['items'])-2
            if kind=='precision_land' and not complete:
                vision=self.vision.snapshot();obs=vision.get('observation')
                fresh=bool(obs and vision['state']=='fresh' and obs['camera_id']=='down' and obs['estimate'] and obs['geometry_valid'])
                if task['_vision_epoch'] is not None and obs and task['_vision_epoch']!=obs['source_epoch']:
                    self._stop('Landing camera source changed; explicit restart required');return None
                if fresh:
                    task['_vision_epoch']=obs['source_epoch']
                    estimate=obs['estimate'];body=estimate['body_frd_m']
                    fresh=estimate['uncertainty_m']<=.35 and body[2]>0
                if fresh:
                    task['_last_landing_estimate']=estimate
                    task['_last_landing_seen']=obs['receive_time']
                    key=(obs['source_epoch'],obs['frame_id'])
                    if key!=task['_last_landing_frame']:
                        self.link.landing_target(body,estimate['distance_m'])
                        task['_last_landing_frame']=key
                    range_m=t.get('rangefinder_m');range_at=t.get('rangefinder_at')
                    if task['phase']=='LANDING' and range_m is not None and range_at and now-range_at<.5 and range_m<=self.profile['precision_landing']['final_descent_range_m'] and math.hypot(*body[:2])<.3:
                        task.update(phase='FINAL_DESCENT',reason='Centered final descent below 2 m; FC owns landing and target-loss policy')
                elif task['phase']!='FINAL_DESCENT':
                    # A missed detection sends no new target packet. Give the FC's
                    # estimator at most the observation TTL to bridge a brief gap.
                    if now-task.get('_last_landing_seen',0)<=self.profile['frame_timeout_s']:
                        return None
                    self._stop('Landing marker lost above final descent; requesting BRAKE');return None
                if task['phase']=='ACQUIRING' and now-task['_started']>=3:
                    task['_initial_mode']=t['mode']
                    command=self.link.command('land');task['_command_id']=command['command_id']
                    task.update(phase='LANDING',reason='Image pose stream acquired; FC LAND controls descent')
        elif kind == 'follow':
            vision = self.vision.snapshot()
            obs = vision.get('observation')
            if not obs or vision['state'] != 'fresh' or not obs['estimate'] or obs['camera_id'] != 'front':
                self._stop('Target pose lost or observation stale; explicit restart required')
                return None
            epoch = obs['source_epoch']
            if task['_vision_epoch'] is not None and task['_vision_epoch'] != epoch:
                self._stop('Camera source epoch changed')
                return None
            task['_vision_epoch'] = epoch
            try:
                return follow_velocity(obs['estimate'],p.get('distance_m',8),self.profile['limits'])
            except ValueError as exc:
                self._stop(str(exc))
                return None
        if complete:
            self._task_state('COMPLETED','Vehicle telemetry confirmed task completion')
            self.authority.revoke('Task completed')
        return None

    def tick(self):
        now = time.monotonic()
        self.loop_hz = 1/(now-self.last_tick) if self.last_tick and now>self.last_tick else 0
        self.last_tick = now
        self.link.poll()
        # Watchdogs run before requests. A late renewal cannot revive an expired lease.
        lease = self.authority.lease
        if lease and lease['source']=='KEYBOARD' and self.authority.tick():
            self._stop('Keyboard lease expired')
        if self.authority.lease:
            t = self.link.telemetry
            task_mode = self.active_task['kind'] if self._task_active() else None
            desired={'land':'LAND','return_land':'RTL','mission':'AUTO'}.get(task_mode,'GUIDED')
            if task_mode=='precision_land' and self.active_task.get('phase')!='ACQUIRING':desired='LAND'
            allowed={desired}
            command=self.link.commands.get(self.active_task.get('_command_id')) if self._task_active() else None
            if command and command['state'] in ('pending','accepted') and now-command['requested_at']<2:
                allowed.add(self.active_task.get('_initial_mode'))
            if not self.link.ready():
                self._stop('Autopilot heartbeat stale',hold=False)
            elif t['mode'] not in allowed:
                self._stop('Observed pilot/FC mode takeover: '+t['mode'],hold=False)
            elif not self._navigation_ready() and task_mode not in ('land',):
                self._stop('Navigation unhealthy; defer flight response to FC failsafe',hold=False)
            elif t['battery_percent'] is not None and t['battery_percent']<15:
                self._stop('Low battery; task stopped, FC battery failsafe remains authoritative')
            elif t['local_ned'] and (math.hypot(*t['local_ned'][:2])>self.profile['limits']['radius_m'] or -t['local_ned'][2]>self.profile['limits']['max_altitude_m']+1):
                self._stop('Task envelope exceeded')
        for _ in range(16):
            try:
                operation,payload,response = self.inbox.get_nowait()
            except queue.Empty:
                break
            try:
                value = self._execute(operation,payload)
                response.put_nowait((True,value))
            except (ValueError,RuntimeError,OSError) as exc:
                response.put_nowait((False,exc))
            except (TypeError,KeyError,AttributeError,IndexError) as exc:
                response.put_nowait((False,ValueError('Invalid operation payload: '+str(exc))))
        velocity = self._task_tick(now)
        lease = self.authority.lease
        if lease and lease['source']=='TASK':
            lease['expires_at'] = now+self.authority.ttl
        if lease:
            intention = velocity if velocity is not None else self.authority.velocity
            # Intention expiry is independent of lease renewal.
            if lease['source']=='KEYBOARD' and now-self.authority.last_intention > self.authority.ttl:
                intention = (0.,0.,0.,0.)
            # Do not send velocity setpoints over goto/takeoff or AUTO/LAND control.
            kind = self.active_task['kind'] if lease['source']=='TASK' and self.active_task else None
            if kind not in ('goto','takeoff_hold','mission','land','return_land','precision_land'):
                altitude = self.link.telemetry['altitude_relative_m']
                if altitude is not None:
                    vertical = intention[2]
                    if altitude <= self.profile['limits']['min_altitude_m'] and vertical > 0 or altitude >= self.profile['limits']['max_altitude_m'] and vertical < 0:
                        intention = (intention[0],intention[1],0.,intention[3])
                dt = .05
                delta = self.profile['limits']['acceleration_mps2']*dt
                if not any(intention):
                    self.actual_velocity = (0.,0.,0.,0.)
                else:
                    self.actual_velocity = tuple(a+max(-delta,min(delta,b-a)) for a,b in zip(self.actual_velocity,intention))
                self.link.velocity(self.actual_velocity)
        if now-self.last_telemetry_log >= .2:
            self.last_telemetry_log = now
            telemetry = self.link.snapshot()
            self.journal.add('telemetry',telemetry=telemetry,authority=self.authority.public())
            if telemetry['connected'] and telemetry['local_ned']:
                n,e,d = telemetry['local_ned']
                self.trail.append([e,n,-d])

    def _run(self):
        while self.active:
            began = time.monotonic()
            try:
                with self.lock:
                    self.tick()
            except Exception as exc:
                with self.lock:
                    self.last_error = str(exc)
                    self.journal.add('error',message='Companion tick failed: '+str(exc))
                    self.authority.revoke('Companion error')
                    if self._task_active():
                        self._task_state('FAILED','Companion transport/control error: '+str(exc))
                    self.link.close()
            time.sleep(max(0,.05-(time.monotonic()-began)))

    def snapshot(self):
        with self.lock:
            return dict(profile=copy.deepcopy(self.profile),telemetry=self.link.snapshot(),authority=self.authority.public(),
                        task=self._public_task(self.active_task) if self.active_task else None,
                        mission=self.link.mission_status(),landing_commission=self.link.parameters.public(),
                        simulation_faults=dict(**self.link.faults.status(),mavlink_blackout=self.link.blackout),vision=self.vision.snapshot(),trail=list(self.trail),
                        companion=dict(loop_hz=round(self.loop_hz,1),error=self.last_error,journal_error=self.journal.error,
                                       session_id=self.journal.session,queue_size=self.inbox.qsize(),
                                       rss_mb=int(Path('/proc/self/statm').read_text().split()[1])*4096/1024/1024),sim_paused=self.sim_paused,
                        event_sequence=self.journal.sequence)

    def close(self):
        self.active = False
        if self.thread.is_alive():
            self.thread.join(timeout=2)
        with self.lock:
            self._stop('Companion shutdown')
            self.link.close()
        self.vision.close()
        self.journal.close()
