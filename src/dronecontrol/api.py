"""Ground and private companion HTTP contracts. No HTTP handler flies the vehicle."""
from __future__ import annotations
import csv
import io
import json
import os
import re
import secrets
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse
import requests
from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context
from werkzeug.exceptions import HTTPException
from .domain import ROOT, Conflict, fields, integer
from .camera import GazeboFrames

sys.path.insert(0,str(ROOT/'third_party/CameraDrone/camera_app'))
from host import create_host_app


def install_errors(app):
    @app.errorhandler(Exception)
    def error(exc):
        if isinstance(exc,HTTPException):
            return jsonify(error=exc.description),exc.code
        if isinstance(exc,Conflict):
            return jsonify(error=str(exc)),409
        if isinstance(exc,(ValueError,TypeError,KeyError)):
            return jsonify(error=str(exc)),400
        if isinstance(exc,(requests.RequestException,RuntimeError,OSError)):
            return jsonify(error=str(exc)),503
        app.logger.exception('Unhandled request error')
        return jsonify(error='Internal error; inspect the service log'),500


def create_companion_app(companion, token):
    app = Flask('dronecontrol-companion')
    app.config['MAX_CONTENT_LENGTH'] = 16384
    install_errors(app)

    @app.before_request
    def authenticate():
        if not secrets.compare_digest(request.headers.get('X-Companion-Token',''),token):
            return jsonify(error='Private companion authentication required'),401
        if request.method == 'POST':
            value = request.get_json()
            if not isinstance(value,dict):
                raise ValueError('Expected a JSON object')
            json.dumps(value,allow_nan=False)

    @app.get('/state')
    def state():
        return jsonify(companion.snapshot())

    @app.get('/profiles')
    def profiles():
        with companion.lock:
            return jsonify(profiles=list(companion.profiles.values()))

    @app.get('/commands/<identifier>')
    def command(identifier):
        with companion.lock:
            if identifier not in companion.link.commands:
                return jsonify(error='Unknown command'),404
            return jsonify(companion.link.commands[identifier])

    @app.get('/tasks')
    def tasks():
        with companion.lock:
            return jsonify(tasks=[companion._public_task(task) for task in companion.tasks.values()])

    @app.get('/events')
    def events():
        after = integer(max(int(request.args.get('after','0')),int(request.headers.get('Last-Event-ID','0'))),'after',0,2**53-1)
        return jsonify(events=companion.journal.since(after),sequence=companion.journal.sequence,session_id=companion.journal.session)

    @app.post('/operations/<operation>')
    def operation(operation):
        result = companion.submit(operation,request.get_json())
        return jsonify(result),202 if operation in ('command','connect','task_start','mission_upload') else 200

    @app.get('/sessions')
    def sessions():
        return jsonify(sessions=[dict(id=path.stem,bytes=path.stat().st_size) for path in sorted((companion.directory/'sessions').glob('*.jsonl'))][-100:])

    @app.get('/sessions/<identifier>')
    def session(identifier):
        if not re.fullmatch(r'[a-f0-9]{32}',identifier):
            raise ValueError('Invalid session identifier')
        path = companion.directory/'sessions'/(identifier+'.jsonl')
        if not path.is_file():
            return jsonify(error='Session not found'),404
        if path.stat().st_size > 128*1024*1024:
            raise ValueError('Session exceeds replay size limit')
        return Response(path.read_bytes(),mimetype='application/x-ndjson',headers={'X-Replay-Read-Only':'true'})

    @app.get('/sessions/<identifier>.csv')
    def session_csv(identifier):
        if not re.fullmatch(r'[a-f0-9]{32}',identifier):
            raise ValueError('Invalid session identifier')
        path=companion.directory/'sessions'/(identifier+'.jsonl')
        if not path.is_file():
            return jsonify(error='Session not found'),404
        def generate():
            columns=['wall_time','monotonic_s','mode','armed','latitude','longitude','altitude_relative_m','battery_percent','control_source']
            output=io.StringIO();writer=csv.DictWriter(output,fieldnames=columns)
            writer.writeheader();yield output.getvalue();output.seek(0);output.truncate(0)
            with path.open() as stream:
                for line in stream:
                    try:event=json.loads(line)
                    except ValueError:continue
                    if event.get('type')!='telemetry':continue
                    telemetry=event['telemetry']
                    row={key:telemetry.get(key) for key in columns}
                    row.update(wall_time=event['wall_time'],monotonic_s=event['monotonic_s'],control_source=event['authority']['source'])
                    writer.writerow(row);yield output.getvalue();output.seek(0);output.truncate(0)
        return Response(generate(),mimetype='text/csv',headers={'X-Replay-Read-Only':'true'})

    @app.get('/diagnostics')
    def diagnostics():
        state = companion.snapshot()
        return jsonify(version='0.1.0',profile=state['profile'],companion=state['companion'],telemetry=state['telemetry'],
                       authority=state['authority'],vision=state['vision'],events=companion.journal.since(max(0,companion.journal.sequence-100)),
                       includes_video=False,dependency_lock=json.loads((ROOT/'dependencies.lock.json').read_text()))
    return app


def create_ground_app(directory, companion_url, token, start_camera=True):
    directory = Path(directory)
    frames = GazeboFrames()
    app = create_host_app(directory/'camera',runtime_path=directory/'camera-private.json',frame_source=frames)
    manager = app.extensions['camera_manager']
    normal_recorder_factory=manager.offline.recorder_factory
    if not manager.offline.settings_path.exists():
        manager.offline.submit('settings',dict(preview_fps=20))
    manager.switch(dict(mode='gazebo'))
    if manager.offline.settings['zoom'] != 1 or manager.offline.settings['rotation'] != 0:
        frames.geometry_valid=False
    if start_camera:
        frames.start()
    app.extensions['gazebo_frames'] = frames
    app.config['MAX_CONTENT_LENGTH'] = 512*1024*1024
    install_errors(app)
    app.view_functions['index'] = lambda: send_from_directory(ROOT/'web','index.html')

    def forward(method, path, payload=None):
        response = requests.request(method,companion_url+path,json=payload,
            headers={'X-Companion-Token':token},timeout=(.3,1.))
        return Response(response.content,status=response.status_code,mimetype=response.headers.get('Content-Type','application/json'))

    def notify(event):
        response = requests.post(companion_url+'/operations/simulation_event',json=dict(event=event),
            headers={'X-Companion-Token':token},timeout=(.3,1.))
        response.raise_for_status()

    @app.before_request
    def local_origin():
        if request.host.split(':',1)[0] not in ('127.0.0.1','localhost'):
            return jsonify(error='Unrecognized local Host header'),403
        if request.method in ('POST','PUT','PATCH','DELETE'):
            origin = request.headers.get('Origin')
            if origin and origin != request.host_url.rstrip('/'):
                return jsonify(error='Cross-origin writes are disabled'),403
            if request.headers.get('Sec-Fetch-Site') == 'cross-site':
                return jsonify(error='Cross-site writes are disabled'),403
            if request.path.startswith('/api/v1/') and request.headers.get('X-DroneControl-Client') != '1':
                return jsonify(error='Use the DroneControl application to change state'),403
            if request.path not in ('/api/inputs',) and request.content_length and request.content_length > 16384:
                return jsonify(error='JSON request exceeds 16 KB'),413
            if request.method != 'POST':
                value = request.get_json()
                if not isinstance(value,dict):
                    raise ValueError('Expected an object')
                json.dumps(value,allow_nan=False)
        # A source or geometry change must revoke active flight authority first.
        if request.method == 'POST' and request.path in ('/api/source','/api/settings','/api/track'):
            if request.path=='/api/source':
                with requests.get(companion_url+'/state',headers={'X-Companion-Token':token},timeout=1) as response:
                    response.raise_for_status()
                    if response.json()['profile']['environment']=='HW' and request.get_json().get('mode')!='pi':
                        raise Conflict('HW profiles cannot select simulation or replay cameras')
            notify('geometry_changed' if request.path == '/api/settings' else 'camera_changed')

    @app.get('/assets/<path:name>')
    def assets(name):
        return send_from_directory(ROOT/'web',name)

    @app.get('/camera-studio')
    def camera_studio():
        from flask import render_template
        return render_template('index.html')

    @app.get('/api/v1/drone/state')
    def state():
        return forward('GET','/state')

    @app.get('/api/v1/drone/health',endpoint='drone_health')
    def health():
        return jsonify(gazebo_camera=frames.status(),camera_source=manager.mode,ground='running')

    @app.get('/api/v1/drone/profiles')
    def profiles():
        return forward('GET','/profiles')

    @app.route('/api/v1/drone/profiles',methods=['POST','PUT'])
    def save_profile():
        return forward('POST','/operations/profile_save',request.get_json())

    @app.delete('/api/v1/drone/profiles/<identifier>')
    def delete_profile(identifier):
        return forward('POST','/operations/profile_delete',dict(id=identifier))

    @app.get('/api/v1/drone/commands/<identifier>')
    def command_status(identifier):
        return forward('GET','/commands/'+identifier)

    @app.get('/api/v1/tasks')
    def tasks():
        return forward('GET','/tasks')

    for path,operation in {
        '/api/v1/drone/connect':'connect','/api/v1/drone/disconnect':'disconnect',
        '/api/v1/drone/commands':'command','/api/v1/drone/lease/acquire':'lease_acquire',
        '/api/v1/drone/lease/renew':'lease_renew','/api/v1/drone/lease/release':'lease_release',
        '/api/v1/drone/intentions':'intention','/api/v1/tasks/start':'task_start',
        '/api/v1/tasks/pause':'task_pause','/api/v1/tasks/cancel':'task_cancel',
        '/api/v1/tasks/resume':'task_resume','/api/v1/tasks/track':'track',
        '/api/v1/tasks/mission/upload':'mission_upload',
        '/api/v1/tasks/mission/validate':'mission_validate',
        '/api/v1/tasks/follow/configure':'follow_configure',
        '/api/v1/tasks/landing/commission':'landing_commission',
    }.items():
        def post(op=operation):
            payload=request.get_json()
            if op == 'connect':
                with requests.get(companion_url+'/profiles',headers={'X-Companion-Token':token},timeout=1) as response:
                    response.raise_for_status()
                    profile=next((p for p in response.json()['profiles'] if p['id']==payload.get('profile_id')),None)
                if profile is None:
                    raise ValueError('Unknown profile')
                if profile['environment']=='HW' and payload.get('confirmed') is not True:
                    raise Conflict('Explicit hardware confirmation required')
                result=forward('POST','/operations/'+op,payload)
                if result.status_code < 300:
                    values=dict(mode=profile['camera_source'])
                    if profile.get('camera_endpoint'):
                        values['camera_url']=profile['camera_endpoint']
                    manager.switch(values)
                    if profile['camera_source']=='gazebo':
                        frames.switch_camera(profile['camera_id'])
                return result
            return forward('POST','/operations/'+op,payload)
        app.add_url_rule(path,operation,post,methods=['POST'])

    @app.get('/api/v1/drone/events')
    def events():
        after = integer(max(int(request.args.get('after','0')),int(request.headers.get('Last-Event-ID','0'))),'after',0,2**53-1)
        def generate():
            cursor = after
            # Snapshot comes first, so reconnect does not depend on an unbounded history.
            try:
                with requests.get(companion_url+'/state',headers={'X-Companion-Token':token},timeout=1) as r:
                    r.raise_for_status()
                    snapshot=r.json()
                    current_session=snapshot['companion']['session_id']
                    if cursor>snapshot['event_sequence']:cursor=0
                    yield 'event: snapshot\ndata: '+json.dumps(snapshot)+'\n\n'
                while True:
                    with requests.get(companion_url+'/events',params={'after':cursor},headers={'X-Companion-Token':token},timeout=1) as r:
                        r.raise_for_status()
                        data = r.json()
                    if data.get('session_id')!=current_session:
                        cursor=0
                        current_session=data.get('session_id')
                        yield 'event: unavailable\ndata: {"reason":"Companion session changed; reconnect for a fresh snapshot"}\n\n'
                        break
                    for event in data['events']:
                        cursor = event['sequence']
                        yield f'id: {cursor}\nevent: {event["type"]}\ndata: '+json.dumps(event)+'\n\n'
                    yield ': heartbeat\n\n'
                    time.sleep(.2)
            except requests.RequestException:
                yield 'event: unavailable\ndata: {"reason":"Companion unavailable; reconnect requires fresh authority"}\n\n'
        return Response(stream_with_context(generate()),mimetype='text/event-stream',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})

    @app.get('/api/v1/drone/sessions')
    def sessions():
        return forward('GET','/sessions')

    @app.get('/api/v1/drone/sessions/<identifier>')
    def replay(identifier):
        return forward('GET','/sessions/'+identifier)

    @app.get('/api/v1/drone/sessions/<identifier>.csv')
    def replay_csv(identifier):
        return forward('GET','/sessions/'+identifier+'.csv')

    @app.get('/api/v1/drone/diagnostics')
    def diagnostics():
        return forward('GET','/diagnostics')

    # Simulation operations are implemented by a process-owning supervisor; no arbitrary shell strings.
    from .simulation import SimulationController
    simulation = SimulationController(directory.parent/'sim',notify)
    app.extensions['simulation'] = simulation

    def require_sim():
        with requests.get(companion_url+'/state',headers={'X-Companion-Token':token},timeout=1) as r:
            r.raise_for_status()
            state = r.json()
        if state['profile']['environment'] != 'SIM':
            raise Conflict('Simulation API is disabled for hardware profiles')
        return state

    @app.get('/api/v1/sim/status')
    def sim_status():
        return jsonify(**simulation.status(),camera=frames.status())

    @app.post('/api/v1/sim/camera')
    def sim_camera():
        require_sim()
        p = fields(request.get_json(),('camera_id',))
        if p['camera_id'] not in ('front','down'):raise ValueError('Choose front or down camera')
        notify('camera_changed')
        frames.switch_camera(p['camera_id'])
        with manager.offline.lock:
            manager.offline.vision.reset_geometry()
            manager.offline.analysis={};manager.offline.analysis_frame=None;manager.offline.frame=None;manager.offline.jpeg=None
            manager.offline.source_generation+=1
        return jsonify(camera_id=frames.camera_id)

    @app.post('/api/v1/sim/start')
    def sim_start():
        state = require_sim()
        if state['authority']['source'] != 'NONE' or state['task'] and state['task']['state'] in ('RUNNING','STARTING'):
            raise Conflict('Stop control and tasks before changing simulation')
        p = fields(request.get_json(),('world',),('seed','headless','sitl_only'))
        if p.get('sitl_only') is not None and not isinstance(p['sitl_only'],bool):
            raise ValueError('sitl_only must be boolean')
        return jsonify(simulation.start(**p)),202

    @app.post('/api/v1/sim/<action>')
    def sim_action(action):
        require_sim()
        if action not in ('stop','pause','resume','reset'):
            raise ValueError('Unknown simulation action')
        return jsonify(getattr(simulation,action)())

    @app.post('/api/v1/sim/fault')
    def fault():
        require_sim()
        p = fields(request.get_json(),('kind','enabled'),('confirmed',))
        if not isinstance(p['enabled'],bool):raise ValueError('enabled must be boolean')
        if p['kind']=='recorder_full':
            if p.get('confirmed') is not True:raise Conflict('Explicit SIM recorder fault confirmation required')
            with manager.offline.lock:
                if manager.offline.recording:raise Conflict('Stop recording before changing the test sink')
                manager.offline.recorder_factory=(lambda path,*a,**kw:normal_recorder_factory(path,*a,sink_path=Path('/dev/full'),**kw)) if p['enabled'] else normal_recorder_factory
            return jsonify(kind=p['kind'],enabled=p['enabled'])
        if p['kind'] in ('gps_loss','gps_glitch','low_battery','mavlink_blackout','journal_full'):
            return forward('POST','/operations/sim_fault',p)
        if p['kind'] != 'video_freeze':raise ValueError('Unsupported SIM fault')
        # Inject the source failure without telling the flight controller about
        # it. The independent observation-age watchdog must detect the stall.
        frames.frozen=p['enabled']
        return jsonify(kind=p['kind'],enabled=frames.frozen)

    from .virtual_rc import VirtualRC
    virtual_rc = VirtualRC()
    app.extensions['virtual_rc'] = virtual_rc

    @app.get('/api/v1/sim/rc')
    def rc_status():
        return jsonify(virtual_rc.status())

    @app.post('/api/v1/sim/rc')
    def rc_submit():
        state = require_sim()
        if state['profile']['vehicle_sysid'] != 1 or state['profile']['endpoint'] != 'udpin:127.0.0.1:14550':
            raise Conflict('Virtual RC is restricted to the fixed isolated SIM endpoint')
        return jsonify(virtual_rc.submit(request.get_json()))

    rewind=threading.Event()
    def relay_rewind():
        while True:
            rewind.wait();rewind.clear()
            for attempt in range(3):
                try:
                    notify('reset')
                    break
                except requests.RequestException:
                    if attempt==2:app.logger.warning('Could not relay simulation clock rewind; inspect companion health')
                    else:time.sleep(.2)
    # One coalescing relay keeps private HTTP off the native sensor callback and
    # invalidates manual authority as well as visual tasks on external rewind.
    frames.reset_callback=lambda reason:rewind.set() if reason=='Simulation clock rewound' else None
    if start_camera:threading.Thread(target=relay_rewind,daemon=True,name='simulation-rewind-relay').start()
    return app
