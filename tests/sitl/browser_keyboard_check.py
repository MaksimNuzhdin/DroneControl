"""Coordinate a real browser input/close check against isolated rendered SITL.

After preflight, the browser must acquire keyboard authority and actually reach
2 m/s. The CUA driver records the release/close time in the stage event file.
"""
import argparse
import json
import math
import time
import uuid
from pathlib import Path
import requests
from dronecontrol.domain import ROOT
from flight_lock import claim
claim()
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--scenario',choices=('release','close','blur','hidden'),required=True);a=p.parse_args()
b='http://127.0.0.1:8766';h={'X-DroneControl-Client':'1','X-Camera-Client':'1'}
event=ROOT/'runtime/browser-input-event.json';event.unlink(missing_ok=True)
stage=ROOT/'runtime/browser-check-stage.json';stage.write_text(json.dumps(dict(state='preflight',scenario=a.scenario)));samples=[];started=time.monotonic();error=None;measured={};unavailable=None;stimulus_verified=False
class StimulusUnavailable(Exception):pass
def get(path):
 r=requests.get(b+path,timeout=2);r.raise_for_status();return r.json()
def post(path,payload):
 r=requests.post(b+path,json=payload,headers=h,timeout=2);r.raise_for_status();return r.json()
def state():
 s=get('/api/v1/drone/state');samples.append(dict(elapsed_s=time.monotonic()-started,telemetry=s['telemetry'],authority=s['authority']));return s
def wait(predicate,seconds):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  s=state()
  if predicate(s):return s
  time.sleep(.06)
 raise AssertionError(samples[-1])
def command(action,**extra):
 c=post('/api/v1/drone/commands',dict(action=action,confirmed=True,request_id=uuid.uuid4().hex,**extra));end=time.monotonic()+50
 while time.monotonic()<end:
  c=get('/api/v1/drone/commands/'+c['command_id'])
  if c['state']=='observed':return
  if c['state'] in ('rejected','timed_out'):raise AssertionError(c)
  time.sleep(.1)
 raise AssertionError(c)
def speed(s):return math.hypot(*s['telemetry']['velocity_ned'][:2])
try:
 s=state();sim=get('/api/v1/sim/status');assert s['profile']['environment']=='SIM' and sim['running'] and not sim['scenario']['sitl_only'] and not s['telemetry']['armed']
 command('guided');command('arm');command('takeoff',altitude_m=10)
 stage.write_text(json.dumps(dict(state='ready',scenario=a.scenario)))
 s=wait(lambda s:s['authority']['source']=='KEYBOARD' and speed(s)>=1.8,90)
 stage.write_text(json.dumps(dict(state='moving',scenario=a.scenario,speed_mps=speed(s))))
 end=time.monotonic()+30
 while not event.exists():
  state()
  if time.monotonic()>end:raise AssertionError('Browser event marker not received')
  time.sleep(.03)
 marked=json.loads(event.read_text());assert marked['scenario']==a.scenario
 if a.scenario in ('blur','hidden'):
  if marked.get('stimulus_verified') is not True:raise StimulusUnavailable(marked.get('reason','Native browser lifecycle transition was not delivered'))
  stimulus_verified=True
 elapsed=time.time()-marked['wall_time_ms']/1000;event_at=time.monotonic()-elapsed
 if a.scenario!='release':wait(lambda s:s['authority']['source']=='NONE',1)
 stopped=wait(lambda s:speed(s)<.3,max(.01,3-(time.monotonic()-event_at)))
 measured=dict(stop_delay_s=time.monotonic()-event_at,final_mps=speed(stopped),scenario=a.scenario)
 assert measured['stop_delay_s']<=3,measured
except StimulusUnavailable as exc:unavailable=str(exc)
except Exception as exc:error=f'{type(exc).__name__}: {exc}'
finally:
 try:
  if state()['telemetry']['armed']:
   command('land');wait(lambda s:s['telemetry']['landed'] and not s['telemetry']['armed'],90)
 except Exception as exc:
  if not error:error='Cleanup: '+str(exc)
 result=dict(result='FAIL' if error else 'NOT RUN' if unavailable else 'PASS',reason=error or unavailable,elapsed_s=time.monotonic()-started,measured=measured,stimulus_verified=stimulus_verified,samples=samples)
 (ROOT/'artifacts'/('gazebo-browser-'+a.scenario+'.json')).write_text(json.dumps(result,indent=2))
 if result['result']=='PASS' and stimulus_verified:
  (ROOT/'artifacts/gazebo-browser-focus-verified.json').write_text(json.dumps(result,indent=2))
 stage.write_text(json.dumps(dict(state='done',scenario=a.scenario,result=result['result'])))
 print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if error:raise SystemExit(1)
if unavailable:raise SystemExit(2)
