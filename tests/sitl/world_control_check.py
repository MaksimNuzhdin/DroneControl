"""Real Gazebo pause/resume and clock rewind, with authority/mission invalidation."""
import json
import time
import uuid
from pathlib import Path
import requests
from flight_lock import claim
claim()
b='http://127.0.0.1:8766';h={'X-DroneControl-Client':'1','X-Camera-Client':'1'}
started=time.monotonic();samples=[];error=None

def get(path):
 r=requests.get(b+path,timeout=2);r.raise_for_status();return r.json()
def post(path,payload):
 r=requests.post(b+path,json=payload,headers=h,timeout=2);r.raise_for_status();return r.json()
def state():
 s=get('/api/v1/drone/state');samples.append(dict(elapsed_s=time.monotonic()-started,telemetry=s['telemetry'],task=s['task'],authority=s['authority']));return s
def wait(predicate,seconds=60):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  s=state()
  if predicate(s):return s
  time.sleep(.1)
 raise AssertionError(samples[-1])
def command(action):
 c=post('/api/v1/drone/commands',dict(action=action,confirmed=True,request_id=uuid.uuid4().hex))
 end=time.monotonic()+10
 while time.monotonic()<end:
  value=get('/api/v1/drone/commands/'+c['command_id'])
  if value['state']=='observed':return
  if value['state'] in ('rejected','timed_out'):raise AssertionError(value)
  time.sleep(.1)
 raise AssertionError(value)
try:
 s=state();sim=get('/api/v1/sim/status')
 assert s['profile']['environment']=='SIM' and sim['running'] and not sim['scenario']['sitl_only'] and not s['telemetry']['armed']
 wait(lambda s:s['telemetry']['connected'] and s['telemetry']['ekf_ok'] and (s['telemetry']['gps_fix'] or 0)>=3,100)
 command('guided');command('arm')
 c=post('/api/v1/drone/commands',dict(action='takeoff',altitude_m=10,confirmed=True,request_id=uuid.uuid4().hex))
 wait(lambda s:s['telemetry']['altitude_relative_m'] is not None and s['telemetry']['altitude_relative_m']>9,50)
 task=post('/api/v1/tasks/start',dict(kind='goto',east_m=0,north_m=20,altitude_m=10,confirmed=True,request_id=uuid.uuid4().hex))
 wait(lambda s:s['telemetry']['velocity_ned'] and abs(s['telemetry']['velocity_ned'][0])>.8)
 post('/api/v1/sim/pause',{})
 wait(lambda s:s['task']['state']=='PAUSED' and s['authority']['source']=='NONE',2)
 time.sleep(3)
 sim=get('/api/v1/sim/status');assert sim['world_metrics']['paused'] and sim['camera']['frame_age_ms']>2000,sim
 post('/api/v1/sim/resume',{})
 wait(lambda s:s['telemetry']['mode']=='BRAKE' and s['telemetry']['connected'],8)
 end=time.monotonic()+3
 while time.monotonic()<end:
  s=state();assert s['authority']['source']=='NONE' and s['task']['state']=='PAUSED';time.sleep(.1)
 command('land');wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],90)
 post('/api/v1/tasks/landing/commission',dict(confirmed=True));wait(lambda s:s['landing_commission']['state']=='verified',10)
 post('/api/v1/tasks/mission/upload',dict(points=[dict(east_m=0,north_m=10,altitude_m=8)]));wait(lambda s:s['mission']['state']=='verified',10)
 epoch=get('/api/v1/sim/status')['camera']['source_epoch'];post('/api/v1/sim/reset',{})
 wait(lambda s:s['authority']['source']=='NONE' and s['mission'] is None and s['landing_commission']['state']=='unverified',3)
 end=time.monotonic()+8
 while time.monotonic()<end:
  sim=get('/api/v1/sim/status')
  if sim['camera']['source_epoch']!=epoch:break
  time.sleep(.1)
 else:raise AssertionError('Clock rewind did not create a new image epoch')
 assert not state()['telemetry']['armed']
except Exception as exc:error=f'{type(exc).__name__}: {exc}'
finally:
 try:
  if state()['telemetry']['armed']:
   command('land');wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],90)
 except Exception as exc:
  if not error:error='Cleanup failed: '+str(exc)
 result=dict(result='FAIL' if error else 'PASS',reason=error,elapsed_s=time.monotonic()-started,samples=samples)
 Path('artifacts/gazebo-world-controls.json').write_text(json.dumps(result,indent=2))
 print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
