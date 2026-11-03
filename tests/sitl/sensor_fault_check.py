"""Real rendered SIM sensor/link faults with observed FC state and restoration."""
import argparse
import json
import math
import time
import uuid
from pathlib import Path
import requests
from flight_lock import claim
claim()
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kind',choices=('gps_loss','gps_glitch','low_battery','mavlink_blackout'),required=True);a=p.parse_args()
B='http://127.0.0.1:8766';H={'X-Camera-Client':'1','X-DroneControl-Client':'1'}
started=time.monotonic();samples=[];checks={};error=None;lease=None;sequence=0;injected=False;restored=False;before=None
def get(path):
 r=requests.get(B+path,timeout=3);r.raise_for_status();return r.json()
def post(path,value):
 r=requests.post(B+path,json=value,headers=H,timeout=3)
 if not r.ok:raise AssertionError(r.text)
 return r.json()
def state():
 s=get('/api/v1/drone/state');samples.append(dict(at=time.monotonic()-started,telemetry=s['telemetry'],authority=s['authority'],faults=s['simulation_faults'],receiver=get('/api/v1/sim/rc')));return s
def refresh(s):
 global sequence
 if lease and s['authority']['source']=='KEYBOARD':
  sequence+=1
  try:
   post('/api/v1/drone/intentions',dict(token=lease['token'],generation=lease['generation'],sequence=sequence,intention=dict(frame='BODY_FRD',forward=0,right=0,down=0,yaw_rate=0,deadman=True)))
  except AssertionError as exc:
   # The health watchdog can revoke between the state read and this request.
   if 'Expired or superseded control lease' not in str(exc) or state()['authority']['source']!='NONE':raise
   checks['revocation_race_rejected_safely']=True
def wait(predicate,seconds=30,maintain=False):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  s=state()
  if predicate(s):return s
  if maintain:refresh(s)
  time.sleep(.08)
 raise AssertionError('Timed out waiting for observed condition')
def command(action,**extra):
 c=post('/api/v1/drone/commands',dict(action=action,confirmed=True,request_id=uuid.uuid4().hex,**extra));end=time.monotonic()+50
 while time.monotonic()<end:
  v=get('/api/v1/drone/commands/'+c['command_id'])
  if v['state']=='observed':return
  if v['state'] in ('rejected','timed_out'):raise AssertionError(v)
  time.sleep(.1)
 raise AssertionError(v)
def fault(enabled):return post('/api/v1/sim/fault',dict(kind=a.kind,enabled=enabled,confirmed=True))
try:
 sim=get('/api/v1/sim/status');s=state()
 assert sim['running'] and not sim['scenario']['sitl_only'] and s['profile']['environment']=='SIM' and not s['telemetry']['armed']
 post('/api/v1/sim/rc',dict(roll=1500,pitch=1500,throttle=1500,yaw=1500,mode_pwm=1500,enabled=False))
 wait(lambda s:s['telemetry']['connected'] and s['telemetry']['ekf_ok'] and (s['telemetry']['gps_fix'] or 0)>=3,100)
 command('guided')
 deadline=time.monotonic()+60
 while True:
  try:command('arm');break
  except AssertionError:
   if time.monotonic()>deadline:raise
   time.sleep(2)
 command('takeoff',altitude_m=10)
 lease=post('/api/v1/drone/lease/acquire',dict(owner='sensor-fault-evaluator',source='KEYBOARD',confirmed=True))
 before=state();refresh(before);fault(True);injected=True
 if a.kind=='mavlink_blackout':
  s=wait(lambda s:s['authority']['source']=='NONE' and not s['telemetry']['connected'],5)
  checks['companion_link_stale_no_authority']=True
  wait(lambda s:get('/api/v1/sim/rc')['observed_mode']=='RTL',15)
  checks['independent_fc_rtl']=True
  wait(lambda s:get('/api/v1/sim/rc')['observed_armed'] is False,80)
  checks['independent_fc_disarm']=True
 else:
  wait(lambda s:(s['simulation_faults'].get('exchange') or {}).get('state')=='verified',8,True)
  checks['parameter_readback_verified']=True
  if a.kind=='gps_loss':
   s=wait(lambda s:(s['telemetry']['gps_fix'] or 0)<3 or (s['telemetry']['gps_age_ms'] or 0)>2000,20,True)
   checks['fc_gps_unhealthy']=True
   wait(lambda s:s['authority']['source']=='NONE',3)
   checks['control_revoked']=True
  elif a.kind=='gps_glitch':
   raw=before['telemetry']['gps_raw_position'];assert raw
   s=wait(lambda s:abs((s['telemetry']['gps_raw_position'] or raw)['latitude']-raw['latitude'])*111320>70,10,True)
   checks['raw_gps_displacement_observed']=True
   end=time.monotonic()+12
   while time.monotonic()<end:
    s=state();refresh(s)
    assert math.hypot(*s['telemetry']['local_ned'][:2])<20,'Rejected GPS glitch must not drive a 100 m navigation jump'
    time.sleep(.08)
   checks['ekf_rejects_large_navigation_jump']=True
  else:
   wait(lambda s:(s['telemetry']['voltage_v'] or 100)<10.5,8,True)
   checks['fc_low_voltage']=True
   wait(lambda s:s['telemetry']['mode'] in ('RTL','LAND') and s['authority']['source']=='NONE',15,True)
   checks['fc_battery_failsafe_no_authority']=True
   wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],80)
   checks['fc_touchdown_disarm']=True
 fault(False);restored=True
 if a.kind!='mavlink_blackout':
  wait(lambda s:(s['simulation_faults'].get('exchange') or {}).get('state')=='verified' and s['simulation_faults']['active'].get(a.kind) is False,8,True)
  checks['original_parameter_restored']=True
 else:wait(lambda s:s['telemetry']['connected'],5)
 s=state()
 if s['authority']['source']=='KEYBOARD':
  sequence+=1;post('/api/v1/drone/lease/release',dict(token=lease['token'],generation=lease['generation'],sequence=sequence))
 time.sleep(2);s=state();assert s['authority']['source']=='NONE'
 checks['no_automatic_authority_restore']=True
except Exception as exc:error=f'{type(exc).__name__}: {exc}'
finally:
 try:
  if injected and not restored:fault(False)
  wait(lambda s:s['telemetry']['connected'],8)
  if state()['telemetry']['armed']:
   command('land');wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],90)
 except Exception as exc:
  if not error:error='Cleanup: '+str(exc)
 result=dict(result='FAIL' if error else 'PASS',kind=a.kind,reason=error,elapsed_s=time.monotonic()-started,checks=checks,before=before,samples=samples)
 Path(f'artifacts/gazebo-fault-{a.kind}.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k not in ('samples','before')},indent=2))
if error:raise SystemExit(1)
