"""Explicit real-Gazebo SIM precision landing trial; no truth in controller."""
import argparse
import json
import math
import time
import uuid
from pathlib import Path
import requests
from flight_lock import claim
claim()
from gazebo_observer import GazeboObserver
from gz.msgs10.pose_pb2 import Pose
from gz.msgs10.boolean_pb2 import Boolean

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--east',type=float,default=0)
p.add_argument('--north',type=float,default=0)
p.add_argument('--loss-height',type=float)
p.add_argument('--abort-height',type=float)
p.add_argument('--output',type=Path,default=Path('artifacts/gazebo-precision-trial.json'))
a=p.parse_args();b='http://127.0.0.1:8766';h={'X-DroneControl-Client':'1','X-Camera-Client':'1'}
started=time.monotonic();samples=[];error=None;touchdown=None;interrupted=False;observer=None;truth_touchdown=None;contacts=None
marker_hidden=False;interruption={}

def marker_visible(visible):
 pose=Pose(name='landing_pad');pose.orientation.w=1
 pose.position.x=0 if visible else 50;pose.position.y=0 if visible else 50
 pose.position.z=.04 # Match the world include; keep the plane above the launch pad.
 deadline=time.monotonic()+5
 while time.monotonic()<deadline:
  ok,response=observer.node.request(f"/world/{sim['scenario']['world']}/set_pose",pose,Pose,Boolean,1000)
  if ok and response.data:return
  time.sleep(.1) # A new native node needs bounded service-discovery time.
 raise AssertionError('Could not change evaluator landing marker stimulus')

def get(path):
 r=requests.get(b+path,timeout=3);r.raise_for_status();return r.json()
def post(path,value):
 r=requests.post(b+path,json=value,headers=h,timeout=3)
 if not r.ok:raise AssertionError(r.text)
 return r.json()
def state():
 s=get('/api/v1/drone/state');s['evaluator_truth']=observer.snapshot() if observer else {};samples.append(dict(elapsed_s=time.monotonic()-started,telemetry=s['telemetry'],task=s['task'],vision=s['vision'],authority=s['authority'],truth=s['evaluator_truth']))
 return s
def wait(predicate,seconds=45):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  s=state()
  if predicate(s):return s
  time.sleep(.1)
 raise AssertionError('Timeout: '+json.dumps(samples[-1])[:1500])
def command(action,**extra):
 c=post('/api/v1/drone/commands',dict(action=action,confirmed=True,request_id=uuid.uuid4().hex,**extra))
 end=time.monotonic()+50
 while time.monotonic()<end:
  c=get('/api/v1/drone/commands/'+c['command_id'])
  if c['state']=='observed':return c
  if c['state'] in ('rejected','timed_out'):raise AssertionError(c)
  time.sleep(.1)
 raise AssertionError(c)
try:
 sim=get('/api/v1/sim/status');s=state()
 assert sim['running'] and not sim['scenario']['sitl_only'] and s['profile']['environment']=='SIM'
 assert not s['telemetry']['armed'],'Start disarmed'
 observer=GazeboObserver(sim['scenario']['world'])
 marker_visible(True)
 wait(lambda s:s['telemetry']['connected'] and s['telemetry']['heartbeat_age_ms'] is not None and s['telemetry']['heartbeat_age_ms']<1500 and s['telemetry']['ekf_ok'] and (s['telemetry']['gps_fix'] or 0)>=3,100)
 post('/api/v1/tasks/landing/commission',dict(confirmed=True))
 s=wait(lambda s:s['landing_commission']['state'] in ('verified','failed'),10)
 assert s['landing_commission']['state']=='verified',s['landing_commission']
 command('guided')
 arm_deadline=time.monotonic()+60
 while True:
  try:
   command('arm');break
  except AssertionError:
   if time.monotonic()>arm_deadline:raise
   time.sleep(2)
 command('takeoff',altitude_m=8)
 post('/api/v1/tasks/start',dict(kind='goto',east_m=a.east,north_m=a.north,altitude_m=8,confirmed=True,request_id=uuid.uuid4().hex))
 wait(lambda s:s['task']['state']=='COMPLETED')
 wait(lambda s:math.hypot(s['telemetry']['local_ned'][0]-a.north,s['telemetry']['local_ned'][1]-a.east)<.2 and math.hypot(*s['telemetry']['velocity_ned'][:2])<.15 and abs(s['telemetry']['altitude_relative_m']-8)<.3)
 post('/api/v1/sim/camera',dict(camera_id='down'))
 s=wait(lambda s:s['vision']['state']=='fresh' and (s['vision'].get('observation') or {}).get('camera_id')=='down' and (s['vision'].get('observation') or {}).get('estimate'))
 command('guided')
 r=requests.get(b+'/api/frame.jpg');r.raise_for_status();a.output.with_suffix('.jpg').write_bytes(r.content)
 admission_id=uuid.uuid4().hex;admission_deadline=time.monotonic()+3
 while True:
  wait(lambda s:s['vision']['state']=='fresh' and bool((s['vision'].get('observation') or {}).get('estimate')),3)
  try:
   post('/api/v1/tasks/start',dict(kind='precision_land',confirmed=True,request_id=admission_id));break
  except AssertionError as exc:
   if 'Fresh calibrated marker pose' not in str(exc) or time.monotonic()>admission_deadline:raise
   time.sleep(.1)
 if a.loss_height is not None or a.abort_height is not None:
  height=a.loss_height if a.loss_height is not None else a.abort_height
  s=wait(lambda s:(s['telemetry']['rangefinder_m'] or 99)<=height,60)
  interrupted_at=time.monotonic()
  if a.loss_height is not None:
   marker_visible(False);marker_hidden=True
  else:
   post('/api/v1/tasks/cancel',dict(task_id=s['task']['task_id']))
  s=wait(lambda s:s['telemetry']['mode']=='BRAKE' and s['authority']['source']=='NONE',3)
  assert s['task']['state'] in ('PAUSED','CANCELLED'),s['task']
  if a.loss_height is not None:assert 'marker lost' in s['task']['reason'].lower(),s['task']
  interruption=dict(observed_brake_s=time.monotonic()-interrupted_at,reason=s['task']['reason'])
  z=s['telemetry']['altitude_relative_m'];time.sleep(2);s=state()
  assert abs(s['telemetry']['altitude_relative_m']-z)<.7
  if marker_hidden:
   marker_visible(True);marker_hidden=False
   wait(lambda s:s['vision']['state']=='fresh' and bool((s['vision'].get('observation') or {}).get('estimate')),5)
   time.sleep(2);s=state();assert s['task']['state']=='PAUSED' and s['authority']['source']=='NONE' and s['telemetry']['mode']=='BRAKE'
  interrupted=True
 else:
  s=wait(lambda s:s['task']['state'] in ('COMPLETED','FAILED','PAUSED'),100)
  assert s['task']['state']=='COMPLETED',s['task']
  assert s['telemetry']['landed'] and not s['telemetry']['armed']
  # Independent evaluator uses FC local navigation here; Gazebo contact truth is a separate acceptance gate.
  truth_touchdown=observer.snapshot().get('drone')
  assert truth_touchdown and time.monotonic()-truth_touchdown['received_at']<1,'Fresh independent pose truth required'
  contacts=observer.contacts()
  assert contacts['last_contact'] and time.monotonic()-contacts['last_contact']['received_at']<1,'Native touchdown contact required'
  assert not contacts['unexpected'],contacts
  touchdown=math.hypot(*truth_touchdown['position'][:2])
  assert touchdown<=.5,touchdown
except Exception as exc:
 error=f'{type(exc).__name__}: {exc}'
finally:
 try:
  if marker_hidden:marker_visible(True)
  post('/api/v1/sim/fault',dict(kind='video_freeze',enabled=False))
  if state()['telemetry']['armed']:
   command('land');wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],90)
 except Exception as exc:
  if not error:error='Cleanup failed: '+str(exc)
 result=dict(result='FAIL' if error else 'PASS',reason=error,scenario=sim.get('scenario') if 'sim' in globals() else None,touchdown_error_m=touchdown,
  touchdown_source='Independent Gazebo model pose + native contact + observed ON_GROUND/disarm',truth_touchdown=truth_touchdown,contacts=contacts,interrupted=interrupted,
  elapsed_s=time.monotonic()-started,offset_enu_m=[a.east,a.north],loss_height_m=a.loss_height,abort_height_m=a.abort_height,interruption=interruption,samples=samples)
 if observer:observer.close()
 a.output.write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
