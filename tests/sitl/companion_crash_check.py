"""Observe real FC GCS failsafe after killing only the owned SIM companion.

The independent virtual receiver observes FC heartbeats without transmitting a
GCS heartbeat. The dead companion cannot send HOLD. Restart restores no lease.
"""
import argparse
import json
import os
import signal
import sys
import time
import uuid
from pathlib import Path
import requests
from flight_lock import claim
claim()
from dronecontrol.domain import ROOT
from dronecontrol.processes import ProcessGroup,identity

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--rendered',action='store_true',help='Require real Gazebo instead of internal physics')
parser.add_argument('--output',type=Path,default=ROOT/'artifacts/sitl-companion-crash.json')
args=parser.parse_args();BASE='http://127.0.0.1:8766';H={'X-Camera-Client':'1','X-DroneControl-Client':'1'}
group=ProcessGroup(ROOT/'runtime/app');stopped=False;error=None;samples=[];started=time.monotonic()

def get(path):
    r=requests.get(BASE+path,timeout=2);r.raise_for_status();return r.json()
def post(path,value):
    r=requests.post(BASE+path,json=value,headers=H,timeout=2)
    if not r.ok:raise RuntimeError(r.text)
    return r.json()
def command(action,**extra):
    c=post('/api/v1/drone/commands',dict(action=action,request_id=uuid.uuid4().hex,confirmed=True,**extra))
    deadline=time.monotonic()+45
    while time.monotonic()<deadline:
        r=get('/api/v1/drone/commands/'+c['command_id'])
        if r['state']=='observed':return
        if r['state'] in ('rejected','timed_out'):raise AssertionError(r)
        time.sleep(.1)
    raise AssertionError('No observed command completion')
try:
    state=get('/api/v1/drone/state');assert state['profile']['environment']=='SIM' and state['profile']['endpoint']=='udpin:127.0.0.1:14550'
    assert not state['telemetry']['armed']
    deadline=time.monotonic()+90
    while not state['telemetry']['ekf_ok'] or state['telemetry']['local_ned'] is None:
        if time.monotonic()>deadline:raise AssertionError('Navigation did not settle')
        time.sleep(.2);state=get('/api/v1/drone/state')
    records=group.status();companion=next(row for row in records if row['name']=='companion' and row['alive'])
    assert 'dronecontrol' in companion['argv'] and 'companion' in companion['argv']
    sim=get('/api/v1/sim/status');assert sim['running'] and sim['scenario']['sitl_only'] is (not args.rendered)
    post('/api/v1/sim/rc',dict(roll=1500,pitch=1500,throttle=1500,yaw=1500,mode_pwm=1500,enabled=False))
    command('guided');command('arm');command('takeoff',altitude_m=10)
    assert get('/api/v1/sim/rc')['observed_armed'] is True
    assert identity(companion['pid'])==companion['identity']
    killed_at=time.monotonic();os.kill(companion['pid'],signal.SIGKILL);stopped=True
    group.stop(['companion'])
    rtl_seen=False;disarmed_seen=False
    deadline=time.monotonic()+80
    while time.monotonic()<deadline:
        observed=get('/api/v1/sim/rc');samples.append(dict(seconds_after_stop=time.monotonic()-killed_at,**observed))
        assert observed['heartbeat_age_ms'] is not None and observed['heartbeat_age_ms']<2000
        if observed['observed_mode']=='RTL':rtl_seen=True
        if rtl_seen and observed['observed_armed'] is False:disarmed_seen=True;break
        time.sleep(.1)
    assert rtl_seen and disarmed_seen,'FC did not execute observed RTL and disarm without companion heartbeat'
except Exception as exc:
    error=f'{type(exc).__name__}: {exc}'
finally:
    if stopped:
        group.start('companion',[sys.executable,'-m','dronecontrol','companion','--directory',str(ROOT/'runtime')],str(ROOT),dict(os.environ,PYTHONPATH=str(ROOT/'src'),GZ_PARTITION='dronecontrol'))
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            try:
                restored=get('/api/v1/drone/state')
                assert restored['authority']['source']=='NONE' and restored['task'] is None and not restored['telemetry']['connected']
                break
            except requests.RequestException:time.sleep(.1)
    result=dict(result='FAIL' if error else 'PASS',reason=error,elapsed_s=time.monotonic()-started,samples=samples,
                profile='Real pinned SITL; FC observed through independent receiver; no GCS heartbeat from observer',scene=sim['scenario'] if 'sim' in globals() else None,hardware='NOT RUN')
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
