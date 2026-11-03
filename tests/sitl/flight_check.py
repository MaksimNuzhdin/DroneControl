"""Real localhost SITL flight check. Never runs during unit-test discovery.

This test authorizes a SIM flight only: GUIDED, arm, takeoff 10 m, keyboard
movement, lease expiry, HOLD, LAND. It explicitly does not establish Gazebo A02.
"""
import argparse
import json
import math
import time
import uuid
from pathlib import Path
import requests
from flight_lock import claim
claim()

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--base',default='http://127.0.0.1:8766')
parser.add_argument('--output',type=Path,default=Path('artifacts/sitl-flight.json'))
args=parser.parse_args()
if args.base!='http://127.0.0.1:8766':
    raise SystemExit('Only the fixed project loopback endpoint is permitted')
h={'X-Camera-Client':'1','X-DroneControl-Client':'1'}
latencies=[];samples=[];commands=[]
def get(path):
    r=requests.get(args.base+path,timeout=2);r.raise_for_status();return r.json()
def post(path,value):
    began=time.monotonic();r=requests.post(args.base+path,json=value,headers=h,timeout=2)
    latencies.append((time.monotonic()-began)*1000)
    if not r.ok:raise RuntimeError(r.text)
    return r.json()
def state():return get('/api/v1/drone/state')
def wait(predicate,seconds=30):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        s=state();samples.append({'elapsed_s':time.monotonic()-started,'telemetry':s['telemetry'],'authority':s['authority']})
        if predicate(s):return s
        time.sleep(.1)
    raise AssertionError('Timed out: '+json.dumps(samples[-1]))
def command(action,**extra):
    result=post('/api/v1/drone/commands',dict(action=action,confirmed=True,request_id=uuid.uuid4().hex,**extra))
    identifier=result['command_id']
    deadline=time.monotonic()+45
    while time.monotonic()<deadline:
        result=get('/api/v1/drone/commands/'+identifier)
        if result['state']=='observed':commands.append(result);return result
        if result['state'] in ('rejected','timed_out'):raise AssertionError(result)
        time.sleep(.1)
    raise AssertionError('No observed completion for '+action)
started=time.monotonic();error=None
try:
    s=state()
    assert s['profile']['environment']=='SIM' and s['profile']['endpoint']=='udpin:127.0.0.1:14550',s['profile']
    assert not s['telemetry']['armed'],'Start this check disarmed'
    wait(lambda s:s['telemetry']['ekf_ok'] and (s['telemetry']['gps_fix'] or 0)>=3,90)
    command('guided');command('arm');command('takeoff',altitude_m=10)
    before=state()['telemetry']['local_ned']
    lease=post('/api/v1/drone/lease/acquire',{'owner':'sitl-flight-check','source':'KEYBOARD','confirmed':True})
    end=time.monotonic()+4;seq=0
    while time.monotonic()<end:
        seq+=1
        post('/api/v1/drone/intentions',dict(token=lease['token'],generation=lease['generation'],sequence=seq,
            intention=dict(frame='BODY_FRD',forward=1,right=0,down=0,yaw_rate=0,deadman=True)))
        time.sleep(.08)
    moving=state()['telemetry'];assert math.dist(moving['local_ned'][:2],before[:2])>2,moving
    stale_at=time.monotonic()
    wait(lambda s:s['authority']['source']=='NONE',1)
    revoked_at=time.monotonic()
    assert revoked_at-stale_at<=.4,revoked_at-stale_at
    stopped=wait(lambda s:math.hypot(*(s['telemetry']['velocity_ned'] or [99,99])[:2])<.3,3)
    stop_delay=time.monotonic()-revoked_at
    assert stop_delay<=3.0,stop_delay
    command('land')
    final=wait(lambda s:s['telemetry']['landed'] is True and not s['telemetry']['armed'],60)
except Exception as exc:
    error=f'{type(exc).__name__}: {exc}'
    try:
        if state()['telemetry']['armed']:post('/api/v1/drone/commands',dict(action='land',request_id=uuid.uuid4().hex))
    except Exception:
        pass
finally:
    result=dict(result='FAIL' if error else 'PASS',reason=error,profile='Real ArduPilot SITL / internal physics / NO rendered video',
                acceptance_A02='NOT RUN — requires real Gazebo frames correlated with motion',elapsed_s=time.monotonic()-started,
                commands=commands,samples=samples,request_p95_ms=sorted(latencies)[max(0,math.ceil(len(latencies)*.95)-1)] if latencies else None)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k not in ('samples','commands')},indent=2))
if error:raise SystemExit(1)
