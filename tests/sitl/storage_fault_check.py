"""SIM-only real OS ENOSPC and encoder failure; never fills the host disk."""
import json
import time
from pathlib import Path
import requests
from flight_lock import claim
claim()
B='http://127.0.0.1:8766';H={'X-Camera-Client':'1','X-DroneControl-Client':'1'}
started=time.monotonic();samples=[];error=None;checks={}
def get(path):
 r=requests.get(B+path,timeout=4);r.raise_for_status();return r.json()
def post(path,values):
 r=requests.post(B+path,json=values,headers=H,timeout=20);r.raise_for_status();return r.json()
def fault(kind,enabled):return post('/api/v1/sim/fault',dict(kind=kind,enabled=enabled,confirmed=True))
def state():
 s=get('/api/v1/drone/state');c=get('/api/status');samples.append(dict(at=time.monotonic()-started,companion=s['companion'],telemetry=s['telemetry'],camera=c));return s,c
def wait(predicate,seconds=10):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  s,c=state()
  if predicate(s,c):return s,c
  time.sleep(.15)
 raise AssertionError('Condition not observed')
try:
 s,c=state();assert s['profile']['environment']=='SIM' and not s['telemetry']['armed']
 assert not c['recording'],'Stop the existing recording first'
 wait(lambda s,c:s['telemetry']['connected'] and c.get('frame_age_ms',9999)<500)
 fault('journal_full',True)
 s,c=wait(lambda s,c:bool(s['companion']['journal_error']))
 assert 'No space left on device' in s['companion']['journal_error'],s['companion']
 checks['os_enospc_observed']=True
 sequence=s['event_sequence'];frame=c['metadata'].get('frame_id')
 time.sleep(2);s,c=state()
 assert s['event_sequence']>sequence and s['companion']['loop_hz']>10 and s['telemetry']['heartbeat_age_ms']<2000
 checks['flight_loop_survives_enospc']=True
 fault('journal_full',False);wait(lambda s,c:not s['companion']['journal_error'])
 fault('recorder_full',True);post('/api/action/record_start',{})
 time.sleep(3)
 try:post('/api/action/record_stop',{})
 except requests.HTTPError:pass # Encoder failure is expected and must be visible.
 s,c=wait(lambda s,c:not c['recording'] and bool(c.get('recording_error')),15)
 checks['encoder_failure_reported']=True
 first=c['metadata'].get('frame_id');time.sleep(2);s,c=state()
 assert c['metadata'].get('frame_id')!=first and c['frame_age_ms']<500 and s['companion']['loop_hz']>10 and s['telemetry']['heartbeat_age_ms']<2000
 checks['camera_and_flight_survive_encoder_failure']=True
 fault('recorder_full',False);post('/api/action/record_start',{});time.sleep(2)
 record=post('/api/action/record_stop',{});assert record['encoded_frames']>10,record
 checks['recording_recovers']=True
except Exception as exc:error=f'{type(exc).__name__}: {exc}'
finally:
 try:
  if get('/api/status')['recording']:
   try:post('/api/action/record_stop',{})
   except requests.HTTPError:pass
  fault('recorder_full',False);fault('journal_full',False)
 except Exception as exc:
  if not error:error='Cleanup failed: '+str(exc)
 result=dict(result='FAIL' if error else 'PASS',reason=error,checks=checks,elapsed_s=time.monotonic()-started,samples=samples)
 Path('artifacts/gazebo-storage-faults.json').write_text(json.dumps(result,indent=2))
 print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
