"""Disarmed real-FC mission exchange interrupted by SIM MAVLink blackout."""
import json
import time
import uuid
from pathlib import Path
import requests
from flight_lock import claim
claim()
B='http://127.0.0.1:8766';H={'X-Camera-Client':'1','X-DroneControl-Client':'1'}
started=time.monotonic();error=None;checks={};samples=[];blackout=False

def get(path):
 r=requests.get(B+path,timeout=3);r.raise_for_status();return r.json()
def post(path,body):
 r=requests.post(B+path,json=body,headers=H,timeout=3);r.raise_for_status();return r.json()
def state():
 s=get('/api/v1/drone/state');samples.append(dict(at=time.monotonic()-started,mission=s['mission'],authority=s['authority'],connected=s['telemetry']['connected']));return s
def wait(predicate,seconds):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  s=state()
  if predicate(s):return s
  time.sleep(.1)
 raise AssertionError('Observed state deadline expired')
def fault(enabled):return post('/api/v1/sim/fault',dict(kind='mavlink_blackout',enabled=enabled,confirmed=True))
try:
 s=state();assert s['profile']['environment']=='SIM' and not s['telemetry']['armed'] and s['authority']['source']=='NONE'
 wait(lambda s:s['telemetry']['connected'] and s['telemetry']['home'] and s['telemetry']['ekf_ok'],100)
 points=[dict(east_m=(i%5)*2,north_m=(i//5)*2,altitude_m=8) for i in range(50)]
 exchange=post('/api/v1/tasks/mission/upload',dict(points=points));fault(True);blackout=True
 s=state();assert s['mission']['state'] in ('uploading','reading'),'Exchange completed before fault; stimulus invalid'
 s=wait(lambda s:s['mission']['state']=='failed',22)
 assert 'protocol timeout' in s['mission']['reason'].lower(),s['mission']
 checks['real_exchange_timeout_observed']=True
 fault(False);blackout=False
 wait(lambda s:s['telemetry']['connected'] and s['telemetry']['home'] and s['telemetry']['ekf_ok'],10)
 r=requests.post(B+'/api/v1/tasks/start',json=dict(kind='mission',confirmed=True,request_id=uuid.uuid4().hex),headers=H,timeout=3)
 assert not r.ok and 'verify' in r.json()['error'].lower(),r.text
 checks['failed_exchange_cannot_execute']=True
 fresh=post('/api/v1/tasks/mission/upload',dict(points=points[:4]));s=wait(lambda s:s['mission']['state'] in ('verified','failed'),15)
 assert s['mission']['state']=='verified' and fresh['mission_id']!=exchange['mission_id'],s['mission']
 assert s['authority']['source']=='NONE' and not s['telemetry']['armed']
 checks['explicit_new_exchange_recovers']=True
except Exception as exc:error=f'{type(exc).__name__}: {exc}'
finally:
 if blackout:
  try:fault(False)
  except Exception as exc:
   if not error:error='Recovery: '+str(exc)
 report=dict(result='FAIL' if error else 'PASS',reason=error,checks=checks,elapsed_s=time.monotonic()-started,samples=samples)
 Path('artifacts/gazebo-mission-timeout.json').write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
