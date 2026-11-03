"""Real SIM-only four-point mission exchange and optional flight execution."""
import argparse
import json
import time
import uuid
from pathlib import Path
import requests

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--fly',action='store_true')
parser.add_argument('--output',type=Path,default=Path('artifacts/sitl-mission.json'))
args=parser.parse_args()
BASE='http://127.0.0.1:8766';H={'X-Camera-Client':'1','X-DroneControl-Client':'1'}
observations=[];started=time.monotonic();error=None

def get(path):
    r=requests.get(BASE+path,timeout=2);r.raise_for_status();return r.json()
def post(path,body):
    r=requests.post(BASE+path,json=body,headers=H,timeout=2)
    if not r.ok:raise RuntimeError(r.text)
    return r.json()
def wait(predicate,seconds=30):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        s=get('/api/v1/drone/state');observations.append(dict(elapsed_s=time.monotonic()-started,telemetry=s['telemetry'],task=s['task'],mission=s['mission']))
        if predicate(s):return s
        time.sleep(.1)
    raise AssertionError('Timeout: '+json.dumps(observations[-1]))
def command(action):
    c=post('/api/v1/drone/commands',dict(action=action,confirmed=True,request_id=uuid.uuid4().hex))
    deadline=time.monotonic()+10
    while time.monotonic()<deadline:
        result=get('/api/v1/drone/commands/'+c['command_id'])
        if result['state']=='observed':return
        if result['state'] in ('rejected','timed_out'):raise AssertionError(result)
        time.sleep(.1)
    raise AssertionError(action+' was not observed')
try:
    s=get('/api/v1/drone/state');assert s['profile']['environment']=='SIM' and s['profile']['endpoint']=='udpin:127.0.0.1:14550'
    assert not s['telemetry']['armed'],'Begin disarmed'
    wait(lambda s:s['telemetry']['ekf_ok'] and (s['telemetry']['gps_fix'] or 0)>=3,90)
    points=[dict(east_m=e,north_m=n,altitude_m=10) for e,n in [(0,10),(10,10),(10,0),(0,0)]]
    upload=post('/api/v1/tasks/mission/upload',dict(points=points))
    s=wait(lambda s:s['mission'] and s['mission']['state'] in ('verified','failed'))
    assert s['mission']['state']=='verified',s['mission']
    if args.fly:
        command('guided');command('arm')
        post('/api/v1/tasks/start',dict(kind='mission',request_id=uuid.uuid4().hex,confirmed=True))
        s=wait(lambda s:s['task'] and s['task']['state'] in ('COMPLETED','FAILED','PAUSED'),180)
        assert s['task']['state']=='COMPLETED',s['task']
        assert s['telemetry']['landed'] is True and not s['telemetry']['armed']
except Exception as exc:
    error=f'{type(exc).__name__}: {exc}'
    try:
        if get('/api/v1/drone/state')['telemetry']['armed']:post('/api/v1/drone/commands',dict(action='land',request_id=uuid.uuid4().hex))
    except Exception:pass
finally:
    result=dict(result='FAIL' if error else 'PASS',reason=error,flight_requested=args.fly,elapsed_s=time.monotonic()-started,
                profile='Genuine pinned ArduCopter SITL / internal quad physics; no Gazebo or collision validation',observations=observations)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='observations'},indent=2))
if error:raise SystemExit(1)
