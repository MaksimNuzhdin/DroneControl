"""Real Gazebo mission pause/resume/cancel with FC-observed BRAKE."""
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
 post('/api/v1/tasks/mission/upload',dict(points=[dict(east_m=e,north_m=n,altitude_m=8) for e,n in [(0,12),(12,12),(12,0),(0,0)]]))
 wait(lambda s:s['mission'] and s['mission']['state']=='verified',15)
 command('guided');command('arm')
 task=post('/api/v1/tasks/start',dict(kind='mission',confirmed=True,request_id=uuid.uuid4().hex))
 wait(lambda s:s['telemetry']['altitude_relative_m']>7 and s['telemetry'].get('mission_current',0)>=2)
 post('/api/v1/tasks/pause',dict(task_id=task['task_id']))
 wait(lambda s:s['task']['state']=='PAUSED' and s['telemetry']['mode']=='BRAKE' and s['authority']['source']=='NONE',3)
 time.sleep(1)
 post('/api/v1/tasks/resume',dict(task_id=task['task_id'],confirmed=True))
 wait(lambda s:s['task']['state']=='RUNNING' and s['telemetry']['mode']=='AUTO',3)
 time.sleep(2)
 post('/api/v1/tasks/cancel',dict(task_id=task['task_id']))
 wait(lambda s:s['task']['state']=='CANCELLED' and s['telemetry']['mode']=='BRAKE' and s['authority']['source']=='NONE',3)
 end=time.monotonic()+10
 while time.monotonic()<end:
  s=state();assert s['telemetry']['mode']=='BRAKE' and s['authority']['source']=='NONE';time.sleep(.2)
except Exception as exc:error=f'{type(exc).__name__}: {exc}'
finally:
 try:
  if state()['telemetry']['armed']:
   command('land');wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],90)
 except Exception as exc:
  if not error:error='Cleanup failed: '+str(exc)
 result=dict(result='FAIL' if error else 'PASS',reason=error,elapsed_s=time.monotonic()-started,samples=samples)
 Path('artifacts/gazebo-mission-interruptions.json').write_text(json.dumps(result,indent=2))
 print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
