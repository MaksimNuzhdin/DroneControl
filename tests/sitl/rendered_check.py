"""Explicit localhost Gazebo closed-loop flight and dead-man expiry check."""
import json
import math
import time
import uuid
from pathlib import Path
import cv2
import numpy as np
import requests
from flight_lock import claim
claim()

BASE='http://127.0.0.1:8766'
HEADERS={'X-DroneControl-Client':'1','X-Camera-Client':'1'}
OUT=Path('artifacts/gazebo-flight.json')
started=time.monotonic();samples=[];steps=[];latencies=[]
def get(path):
    response=requests.get(BASE+path,timeout=3);response.raise_for_status();return response.json()
def post(path,body):
    t=time.monotonic();r=requests.post(BASE+path,json=body,headers=HEADERS,timeout=3)
    latencies.append((time.monotonic()-t)*1000)
    if not r.ok:raise AssertionError(r.text)
    return r.json()
def state():
    s=get('/api/v1/drone/state');samples.append(dict(elapsed_s=time.monotonic()-started,telemetry=s['telemetry'],authority=s['authority']))
    return s
def wait(predicate,timeout=45):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        s=state()
        if predicate(s):return s
        time.sleep(.08)
    raise AssertionError('Timeout: '+json.dumps(samples[-1]))
def command(action,**extra):
    c=post('/api/v1/drone/commands',dict(action=action,confirmed=True,request_id=uuid.uuid4().hex,**extra))
    end=time.monotonic()+60
    while time.monotonic()<end:
        c=get('/api/v1/drone/commands/'+c['command_id'])
        if c['state']=='observed':return c
        if c['state'] in ('rejected','timed_out'):raise AssertionError(c)
        time.sleep(.1)
    raise AssertionError(c)
def frame(name):
    r=requests.get(BASE+'/api/frame.jpg',timeout=2);r.raise_for_status()
    metadata=json.loads(r.headers['X-Camera-Frame'])
    assert metadata['Source']=='gazebo' and time.monotonic()-metadata['receive_time']<.5,metadata
    Path('artifacts/'+name+'.jpg').write_bytes(r.content)
    return cv2.imdecode(np.frombuffer(r.content,np.uint8),cv2.IMREAD_COLOR)
def speed(s):return math.hypot(*s['telemetry']['velocity_ned'][:2])
def move(forward=0,yaw=0,seconds=4):
    lease=post('/api/v1/drone/lease/acquire',dict(source='KEYBOARD',owner='rendered-acceptance',confirmed=True))
    end=time.monotonic()+seconds;seq=0
    while time.monotonic()<end:
        seq+=1
        post('/api/v1/drone/intentions',dict(token=lease['token'],generation=lease['generation'],sequence=seq,
            intention=dict(frame='BODY_FRD',forward=forward,right=0,down=0,yaw_rate=yaw,deadman=True)))
        state();time.sleep(.06)
    return lease,seq
error=None
try:
    sim=get('/api/v1/sim/status')
    ready_deadline=time.monotonic()+30
    while not sim['running'] and time.monotonic()<ready_deadline:
        time.sleep(.2);sim=get('/api/v1/sim/status')
    assert sim['running'] and not sim['scenario']['sitl_only'] and sim['scenario']['world']=='field',sim
    s=state();assert s['profile']['environment']=='SIM' and not s['telemetry']['armed']
    wait(lambda s:s['telemetry']['ekf_ok'] and (s['telemetry']['gps_fix'] or 0)>=3,100)
    command('guided')
    arm_deadline=time.monotonic()+60
    while True:
        try:
            command('arm');break
        except AssertionError:
            if time.monotonic()>arm_deadline:raise
            time.sleep(2)
    command('takeoff',altitude_m=10)
    start=wait(lambda s:abs(s['telemetry']['altitude_relative_m']-10)<.7)
    image_before=frame('gazebo-flight-hover')
    before=start['telemetry']['local_ned']
    lease,seq=move(forward=1,seconds=5)
    moving=state();moving_speed=speed(moving)
    assert moving_speed>=1.8, moving_speed
    assert math.dist(before[:2],moving['telemetry']['local_ned'][:2])>4
    # Deliberately disappear without release/keyup: the independent TTL must act.
    stale_at=time.monotonic()
    revoked=wait(lambda s:s['authority']['source']=='NONE',1)
    revocation_delay=time.monotonic()-stale_at
    assert revocation_delay<=.4,revocation_delay
    stopped=wait(lambda s:speed(s)<.3,3)
    stop_delay=time.monotonic()-stale_at
    steps.append(dict(action='expiry_stop',revocation_s=revocation_delay,stop_s=stop_delay,initial_mps=moving_speed,final_mps=speed(stopped)))
    command('guided');before=state()['telemetry']['local_ned'];move(forward=-1,seconds=4)
    assert math.dist(before[:2],state()['telemetry']['local_ned'][:2])>3
    wait(lambda s:s['authority']['source']=='NONE',1);command('hold')
    wait(lambda s:speed(s)<.3,5)
    command('guided');heading=state()['telemetry']['heading_rad'];move(yaw=1,seconds=3)
    wait(lambda s:s['authority']['source']=='NONE',1);command('hold');time.sleep(.5)
    after=state()['telemetry']['heading_rad']
    angle=abs(math.atan2(math.sin(after-heading),math.cos(after-heading)))
    assert angle>.7,angle
    image_after=frame('gazebo-flight-yaw')
    change=float(np.mean(cv2.absdiff(image_before,image_after)))
    assert change>1,change
    steps.append(dict(action='yaw',change_rad=angle,image_mean_abs_difference=change))
    command('land');wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],70)
except Exception as exc:
    error=f'{type(exc).__name__}: {exc}'
finally:
    try:
        if state()['telemetry']['armed']:
            command('land');wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],90)
    except Exception as exc:
        steps.append(dict(cleanup_error=str(exc)))
    report=dict(result='FAIL' if error else 'PASS',reason=error,elapsed_s=time.monotonic()-started,
        profile='Pinned ArduCopter JSON physics + Gazebo Harmonic onboard 720p30',steps=steps,samples=samples,
        request_p95_ms=float(np.percentile(latencies,95)) if latencies else None)
    OUT.write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
