"""Kill only the owned SIM ground process at 2 m/s; measure companion stop."""
import json
import math
import os
import signal
import sys
import time
import uuid
from pathlib import Path
import requests
from dronecontrol.domain import ROOT
from dronecontrol.processes import ProcessGroup,identity
from flight_lock import claim
claim()
H={'X-Camera-Client':'1','X-DroneControl-Client':'1'};B='http://127.0.0.1:8766';private='http://127.0.0.1:8767';auth={'X-Companion-Token':(ROOT/'runtime/companion-token').read_text()}
group=ProcessGroup(ROOT/'runtime/app');started=time.monotonic();samples=[];error=None;killed=False;measured={}
def get(path):
 r=requests.get(B+path,timeout=2);r.raise_for_status();return r.json()
def post(path,payload):
 r=requests.post(B+path,json=payload,headers=H,timeout=2);r.raise_for_status();return r.json()
def state():
 r=requests.get(private+'/state',headers=auth,timeout=2);r.raise_for_status();s=r.json();samples.append(dict(at=time.monotonic()-started,telemetry=s['telemetry'],authority=s['authority']));return s
def command(action,**extra):
 c=post('/api/v1/drone/commands',dict(action=action,confirmed=True,request_id=uuid.uuid4().hex,**extra));end=time.monotonic()+50
 while time.monotonic()<end:
  v=get('/api/v1/drone/commands/'+c['command_id'])
  if v['state']=='observed':return
  if v['state'] in ('rejected','timed_out'):raise AssertionError(v)
  time.sleep(.1)
 raise AssertionError(v)
def speed(s):return math.hypot(*s['telemetry']['velocity_ned'][:2])
try:
 s=state();assert s['profile']['environment']=='SIM' and not s['telemetry']['armed']
 sim=get('/api/v1/sim/status');assert sim['running'] and not sim['scenario']['sitl_only']
 ground=next(r for r in group.status() if r['name']=='ground' and r['alive'])
 assert identity(ground['pid'])==ground['identity'] and 'dronecontrol' in ground['argv']
 command('guided');command('arm');command('takeoff',altitude_m=10)
 lease=post('/api/v1/drone/lease/acquire',dict(owner='ground-crash-evaluator',source='KEYBOARD',confirmed=True));sequence=0;end=time.monotonic()+6
 while time.monotonic()<end:
  sequence+=1
  post('/api/v1/drone/intentions',dict(token=lease['token'],generation=lease['generation'],sequence=sequence,intention=dict(frame='BODY_FRD',forward=1,right=0,down=0,yaw_rate=0,deadman=True)))
  time.sleep(.07)
 assert speed(state())>=1.8
 assert identity(ground['pid'])==ground['identity'];at=time.monotonic();os.kill(ground['pid'],signal.SIGKILL);killed=True
 revoked=None;stopped=None
 while time.monotonic()-at<3:
  s=state()
  if s['authority']['source']=='NONE' and revoked is None:revoked=time.monotonic()-at
  if speed(s)<.3:stopped=time.monotonic()-at;break
  time.sleep(.03)
 assert revoked is not None and revoked<.5 and stopped is not None,(revoked,stopped)
 assert s['telemetry']['mode']=='BRAKE' and s['telemetry']['armed']
 measured=dict(authority_revoke_s=revoked,stop_delay_s=stopped,final_speed_mps=speed(s),observed_mode=s['telemetry']['mode'])
except Exception as exc:error=f'{type(exc).__name__}: {exc}'
finally:
 try:
  if killed:
   group.stop(['ground']);group.start('ground',[sys.executable,'-m','dronecontrol','ground','--directory',str(ROOT/'runtime')],str(ROOT),dict(os.environ,PYTHONPATH=str(ROOT/'src')))
   end=time.monotonic()+12
   while time.monotonic()<end:
    try:get('/api/v1/drone/state');break
    except requests.RequestException:time.sleep(.1)
   assert state()['authority']['source']=='NONE'
  if state()['telemetry']['armed']:
   command('land');end=time.monotonic()+90
   while time.monotonic()<end:
    s=state()
    if s['telemetry']['landed'] and not s['telemetry']['armed']:break
    time.sleep(.1)
   else:raise AssertionError('Cleanup landing timed out')
 except Exception as exc:
  if not error:error='Cleanup: '+str(exc)
 result=dict(result='FAIL' if error else 'PASS',reason=error,elapsed_s=time.monotonic()-started,measured=measured,samples=samples)
 (ROOT/'artifacts/gazebo-ground-crash.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
