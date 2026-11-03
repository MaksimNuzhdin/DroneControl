"""Real, explicitly isolated SIM virtual-RC takeover and 10 s non-restoration check."""
import argparse
import json
import time
import uuid
from pathlib import Path
import requests
from flight_lock import claim
claim()

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output',type=Path,default=Path('artifacts/sitl-virtual-rc.json'))
args=parser.parse_args();BASE='http://127.0.0.1:8766';H={'X-Camera-Client':'1','X-DroneControl-Client':'1'}
started=time.monotonic();samples=[];error=None

def get(path):
    r=requests.get(BASE+path,timeout=2);r.raise_for_status();return r.json()
def post(path,value):
    r=requests.post(BASE+path,json=value,headers=H,timeout=2)
    if not r.ok:raise RuntimeError(r.text)
    return r.json()
def command(action,**extra):
    result=post('/api/v1/drone/commands',dict(action=action,request_id=uuid.uuid4().hex,confirmed=True,**extra))
    deadline=time.monotonic()+45
    while time.monotonic()<deadline:
        value=get('/api/v1/drone/commands/'+result['command_id'])
        if value['state']=='observed':return
        if value['state'] in ('rejected','timed_out'):raise AssertionError(value)
        time.sleep(.1)
    raise AssertionError('Command was not observed: '+action)
rc=dict(roll=1500,pitch=1500,throttle=1500,yaw=1500,mode_pwm=1500,enabled=True)
try:
    state=get('/api/v1/drone/state');assert state['profile']['environment']=='SIM' and state['profile']['endpoint']=='udpin:127.0.0.1:14550'
    assert not state['telemetry']['armed']
    command('guided');command('arm');command('takeoff',altitude_m=10)
    lease=post('/api/v1/drone/lease/acquire',dict(owner='rc-check',source='KEYBOARD',confirmed=True))
    post('/api/v1/drone/intentions',dict(token=lease['token'],generation=lease['generation'],sequence=1,
        intention=dict(frame='BODY_FRD',forward=0,right=0,down=0,yaw_rate=0,deadman=True)))
    # Acquire the separate receiver immediately; no direct mode command is used for takeover.
    post('/api/v1/sim/rc',rc)
    deadline=time.monotonic()+3;observed_at=None;sequence=1
    while time.monotonic()<deadline:
        post('/api/v1/sim/rc',rc);s=get('/api/v1/drone/state')
        samples.append(dict(elapsed_s=time.monotonic()-started,mode=s['telemetry']['mode'],authority=s['authority']))
        if s['telemetry']['mode']=='LOITER' and s['authority']['source']=='NONE':
            assert 'takeover' in s['authority']['reason'].lower(),s['authority']
            observed_at=time.monotonic();break
        if s['authority']['source']=='KEYBOARD':
            sequence+=1
            try:post('/api/v1/drone/lease/renew',dict(token=lease['token'],generation=lease['generation'],sequence=sequence))
            except RuntimeError:
                latest=get('/api/v1/drone/state')
                if latest['telemetry']['mode']!='LOITER':raise
        time.sleep(.05)
    assert observed_at is not None,'FC never confirmed virtual receiver LOITER takeover'
    while time.monotonic()-observed_at<10:
        post('/api/v1/sim/rc',rc);s=get('/api/v1/drone/state');samples.append(dict(elapsed_s=time.monotonic()-started,mode=s['telemetry']['mode'],authority=s['authority']))
        assert s['telemetry']['mode']=='LOITER' and s['authority']['source']=='NONE',s
        time.sleep(.08)
    post('/api/v1/sim/rc',dict(rc,enabled=False))
    command('land')
    deadline=time.monotonic()+60
    while time.monotonic()<deadline:
        s=get('/api/v1/drone/state')
        if s['telemetry']['landed'] is True and not s['telemetry']['armed']:break
        time.sleep(.1)
    else:raise AssertionError('Landing did not finish')
except Exception as exc:
    error=f'{type(exc).__name__}: {exc}'
    try:post('/api/v1/sim/rc',dict(rc,enabled=False));post('/api/v1/drone/commands',dict(action='land',request_id=uuid.uuid4().hex))
    except Exception:pass
finally:
    result=dict(result='FAIL' if error else 'PASS',reason=error,elapsed_s=time.monotonic()-started,samples=samples,
                physical_receiver='NOT RUN',profile='Real pinned ArduCopter, independent serial1 virtual receiver',scene=get('/api/v1/sim/status')['scenario'])
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
