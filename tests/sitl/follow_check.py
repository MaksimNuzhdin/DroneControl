"""60-second rendered metric follow; truth is confined to this evaluator."""
import argparse
import json
import math
import time
import uuid
from pathlib import Path
import numpy as np
import requests
from flight_lock import claim
from gazebo_observer import GazeboObserver
from dronecontrol.domain import ROOT
claim()
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--occlusion',action='store_true',help='URBAN building occlusion and explicit recovery check')
p.add_argument('--output',type=Path,default=Path('artifacts/gazebo-follow.json'))
a=p.parse_args();b='http://127.0.0.1:8766';h={'X-DroneControl-Client':'1','X-Camera-Client':'1'}
started=time.monotonic();saved_frame_at=-10;rows=[];error=None;observer=None;metrics={};loss={}
control=ROOT/'runtime/sim/target-control.json';motion_id=uuid.uuid4().hex

def stimulus(enabled):
 temporary=control.with_suffix('.tmp');temporary.write_text(json.dumps(dict(motion_enabled=enabled,reset_id=motion_id,trajectory='occlusion' if a.occlusion else 'corridor')));temporary.replace(control)
def get(path):
 r=requests.get(b+path,timeout=2);r.raise_for_status();return r.json()
def post(path,value):
 r=requests.post(b+path,json=value,headers=h,timeout=2)
 if not r.ok:raise AssertionError(r.text)
 return r.json()
def state():return get('/api/v1/drone/state')
def wait(predicate,seconds=60):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  s=state()
  if predicate(s):return s
  time.sleep(.1)
 raise AssertionError(json.dumps(s)[:1500])
def command(action,**extra):
 c=post('/api/v1/drone/commands',dict(action=action,confirmed=True,request_id=uuid.uuid4().hex,**extra))
 end=time.monotonic()+50
 while time.monotonic()<end:
  r=get('/api/v1/drone/commands/'+c['command_id'])
  if r['state']=='observed':return r
  if r['state'] in ('rejected','timed_out'):raise AssertionError(r)
  time.sleep(.1)
 raise AssertionError(r)
try:
 s=state();sim=get('/api/v1/sim/status')
 assert s['profile']['environment']=='SIM' and s['profile']['endpoint']=='udpin:127.0.0.1:14550'
 assert sim['running'] and not sim['scenario']['sitl_only'] and not s['telemetry']['armed']
 assert not a.occlusion or sim['scenario']['world']=='urban'
 observer=GazeboObserver(sim['scenario']['world']);stimulus(False)
 post('/api/v1/sim/camera',dict(camera_id='front'))
 wait(lambda s:s['telemetry']['ekf_ok'] and (s['telemetry']['gps_fix'] or 0)>=3,100)
 command('guided')
 arm_deadline=time.monotonic()+60
 while True:
  try:command('arm');break
  except AssertionError:
   if time.monotonic()>arm_deadline:raise
   time.sleep(2)
 command('takeoff',altitude_m=10)
 post('/api/v1/tasks/start',dict(kind='goto',east_m=-28 if a.occlusion else 0,north_m=10 if a.occlusion else 4,altitude_m=10,request_id=uuid.uuid4().hex,confirmed=True))
 wait(lambda s:s['task']['state']=='COMPLETED');time.sleep(2)
 # A previous run may have landed beyond the target. Explicitly align north
 # from observed yaw; no target truth is used to steer the controller.
 lease=post('/api/v1/drone/lease/acquire',dict(owner='follow-setup-yaw',source='KEYBOARD',confirmed=True))
 sequence=0;yaw_deadline=time.monotonic()+20
 while time.monotonic()<yaw_deadline:
  heading=state()['telemetry']['heading_rad'];error_yaw=math.atan2(-math.sin(heading),math.cos(heading))
  if abs(error_yaw)<.03:break
  sequence+=1
  post('/api/v1/drone/intentions',dict(token=lease['token'],generation=lease['generation'],sequence=sequence,intention=dict(frame='BODY_FRD',forward=0,right=0,down=0,yaw_rate=max(-1,min(1,error_yaw*2)),deadman=True)))
  time.sleep(.06)
 else:raise AssertionError('Observed yaw did not align north')
 post('/api/v1/drone/lease/release',dict(token=lease['token'],generation=lease['generation'],sequence=sequence+1))
 wait(lambda s:s['telemetry']['mode']=='BRAKE',3);command('guided')
 wait(lambda s:s['vision']['state']=='fresh' and (s['vision'].get('observation') or {}).get('camera_id')=='front' and (s['vision'].get('observation') or {}).get('estimate'))
 post('/api/v1/tasks/start',dict(kind='follow',distance_m=8,confirmed=True,request_id=uuid.uuid4().hex))
 stimulus(True)
 initial=observer.snapshot()['drone']['simulation_time'];deadline=time.monotonic()+100;loss_began=None
 while time.monotonic()<deadline:
  s=state();truth=observer.snapshot()
  assert 'drone' in truth and 'follow_target' in truth
  elapsed=truth['drone']['simulation_time']-initial
  obs=s['vision'].get('observation') or {};estimate=obs.get('estimate')
  visible=bool(s['vision']['state']=='fresh' and obs.get('camera_id')=='front' and estimate)
  if not visible and loss_began is None:loss_began=time.monotonic()
  elif visible:loss_began=None
  target=truth['follow_target']['position'];drone=truth['drone']['position']
  rows.append(dict(elapsed_s=elapsed,visible=visible,
   center_error=abs(estimate['center_normalized'][0]-.5) if visible else None,
   distance_m=math.dist(target[:2],drone[:2]),truth=truth,task=s['task'],vision=s['vision'],telemetry=s['telemetry']))
  if elapsed-saved_frame_at>=10:
   frame=requests.get(b+'/api/frame.jpg',timeout=2)
   if frame.ok:a.output.with_name(a.output.stem+'-frame-'+str(int(elapsed))+'.jpg').write_bytes(frame.content)
   saved_frame_at=elapsed
  if a.occlusion and s['task']['state']=='PAUSED':
   assert not visible and target[1]>=23.5,'Loss must correspond to actual building occlusion'
   wait(lambda s:s['telemetry']['mode']=='BRAKE' and s['authority']['source']=='NONE',3)
   loss=dict(additional_wait_for_observed_brake_s=time.monotonic()-loss_began,truth=truth,
    latency_scope='Additional wait after observing PAUSED; not full occlusion-to-stop latency')
   frame=requests.get(b+'/api/frame.jpg',timeout=2);frame.raise_for_status();a.output.with_suffix('.jpg').write_bytes(frame.content)
   motion_id=uuid.uuid4().hex;stimulus(False)
   wait(lambda s:s['vision']['state']=='fresh' and bool((s['vision'].get('observation') or {}).get('estimate')),10)
   time.sleep(2);s=state()
   assert s['task']['state']=='PAUSED' and s['authority']['source']=='NONE' and s['telemetry']['mode']=='BRAKE'
   assert not observer.contacts()['unexpected']
   metrics=dict(building_occlusion=True,restored_target_no_auto_resume=True,duration_sim_s=elapsed)
   break
  assert s['task']['state']=='RUNNING',s['task']
  if elapsed>=60:break
  time.sleep(.1)
 if a.occlusion:
  assert metrics.get('building_occlusion'),'Target did not become occluded'
 else:
  assert rows[-1]['elapsed_s']>=60,'60 seconds of simulation required'
  scored=[r for r in rows if r['elapsed_s']>=10]
  metrics=dict(duration_sim_s=rows[-1]['elapsed_s'],visibility_fraction=float(np.mean([r['visible'] for r in scored])),
   center_error_p95=float(np.percentile([r['center_error'] for r in scored if r['center_error'] is not None],95)),
   distance_error_m_p95=float(np.percentile([abs(r['distance_m']-8) for r in scored],95)))
  assert metrics['visibility_fraction']>=.9,metrics
  assert metrics['center_error_p95']<=.15,metrics
  assert metrics['distance_error_m_p95']<=2,metrics
  began=time.monotonic();post('/api/v1/sim/fault',dict(kind='video_freeze',enabled=True))
  s=wait(lambda s:s['telemetry']['mode']=='BRAKE' and s['authority']['source']=='NONE',3)
  loss=dict(freeze_to_observed_brake_s=time.monotonic()-began,task=s['task'])
  post('/api/v1/sim/fault',dict(kind='video_freeze',enabled=False));time.sleep(2);s=state()
  assert s['task']['state']=='PAUSED' and s['authority']['source']=='NONE' and s['telemetry']['mode']=='BRAKE'
  r=requests.get(b+'/api/frame.jpg');r.raise_for_status();a.output.with_suffix('.jpg').write_bytes(r.content)
except Exception as exc:error=f'{type(exc).__name__}: {exc}'
finally:
 try:
  stimulus(False);post('/api/v1/sim/fault',dict(kind='video_freeze',enabled=False))
  if state()['telemetry']['armed']:
   command('land');wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],90)
 except Exception as exc:
  if not error:error='Cleanup: '+str(exc)
 contacts=observer.contacts() if observer else None
 if observer:observer.close()
 result=dict(result='FAIL' if error else 'PASS',reason=error,elapsed_s=time.monotonic()-started,metrics=metrics,loss=loss,
  scene=sim['scenario'] if 'sim' in globals() else None,contacts=contacts,samples=rows)
 a.output.write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
