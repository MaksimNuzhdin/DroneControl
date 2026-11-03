"""Prepared clean-checkout restart inside a network namespace with no Internet.

Requires an unused checkout/runtime and loopback + local multicast only. Builds
must be prepared first. This script never changes the host network itself.
"""
import errno
import json
import os
import socket
import subprocess
import time
from pathlib import Path
import cv2
import numpy as np
import requests
import dronecontrol
from dronecontrol.domain import ROOT
from dronecontrol.processes import ProcessGroup

started=time.monotonic();cycles=[];error=None;owned_started=False
B='http://127.0.0.1:8766';H={'X-Camera-Client':'1','X-DroneControl-Client':'1'}
def run(script,*args):
 subprocess.run([str(ROOT/'scripts'/script),*args],cwd=ROOT,check=True,stdout=subprocess.DEVNULL,timeout=40)
def get(path):
 r=requests.get(B+path,timeout=3);r.raise_for_status();return r.json()
def post(path,data):
 r=requests.post(B+path,json=data,headers=H,timeout=4);r.raise_for_status();return r.json()
def wait(predicate,seconds=100):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  state=get('/api/v1/drone/state');sim=get('/api/v1/sim/status')
  if predicate(state,sim):return state,sim
  time.sleep(.15)
 raise AssertionError('Prepared offline FC/camera readiness timed out')
def frame(camera):
 post('/api/v1/sim/camera',dict(camera_id=camera));end=time.monotonic()+8
 while time.monotonic()<end:
  r=requests.get(B+'/api/frame.jpg',timeout=3)
  if r.ok:
   metadata=json.loads(r.headers.get('X-Camera-Frame','{}'))
   if metadata.get('camera_id')==camera:
    image=cv2.imdecode(np.frombuffer(r.content,np.uint8),cv2.IMREAD_COLOR)
    assert image is not None and image.shape==(720,1280,3)
    assert metadata.get('geometry_valid') and metadata.get('frame_id')
    return dict(shape=list(image.shape),metadata=metadata)
  time.sleep(.1)
 raise AssertionError('Fresh '+camera+' frame not received')
try:
 assert Path(dronecontrol.__file__).resolve().is_relative_to(ROOT),'Imported a different checkout'
 assert not subprocess.check_output(['ip','route','show','default']).strip(),'Run in a private namespace without a default route'
 try:
  with socket.create_connection(('1.1.1.1',443),timeout=1):
   raise AssertionError('External TCP is reachable; this is not the offline test namespace')
 except OSError as exc:
  assert exc.errno in (errno.ENETUNREACH,errno.EHOSTUNREACH),exc
 for folder in ('app','sim'):
  assert not any(p['alive'] for p in ProcessGroup(ROOT/'runtime'/folder).status()),'Use an unused checkout/runtime'
 for cycle in range(2):
  owned_started=True;run('run_app.sh');run('run_sim.sh','--world','field','--seed','7')
  initial=get('/api/v1/drone/state')
  assert initial['authority']['source']=='NONE' and initial['task'] is None and not initial['telemetry']['connected']
  post('/api/v1/drone/connect',dict(profile_id='sim-local'))
  state,sim=wait(lambda s,w:s['telemetry']['connected'] and s['telemetry']['ekf_ok'] and (s['telemetry']['gps_fix'] or 0)>=3 and w['camera']['frame_age_ms'] is not None and w['camera']['frame_age_ms']<500)
  assert not state['telemetry']['armed'] and state['authority']['source']=='NONE' and not sim['scenario']['sitl_only']
  cycles.append(dict(cycle=cycle+1,scenario=sim['scenario'],camera=sim['camera'],front=frame('front'),down=frame('down')))
  run('stop_sim.sh');run('stop_app.sh');owned_started=False
except Exception as exc:error=f'{type(exc).__name__}: {exc}'
finally:
 if owned_started:
  for script in ('stop_sim.sh','stop_app.sh'):
   try:run(script)
   except Exception as exc:
    if not error:error='Cleanup: '+str(exc)
 report=dict(result='FAIL' if error else 'PASS',reason=error,elapsed_s=time.monotonic()-started,
  checkout=str(ROOT),commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
  network_namespace=os.readlink('/proc/self/ns/net'),external_tcp='ENETUNREACH/EHOSTUNREACH',default_route=False,
  provenance='Clean Git checkout and separate virtualenv/build directories; pinned Git objects cached locally; no build products copied',cycles=cycles)
 target=ROOT/'artifacts/gazebo-clean-offline.json';target.parent.mkdir(exist_ok=True);target.write_text(json.dumps(report,indent=2))
 print(json.dumps({k:v for k,v in report.items() if k!='cycles'},indent=2))
if error:raise SystemExit(1)
