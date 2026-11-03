"""SIM-only visual target motion. This process is not imported by flight logic.

The static visual target is moved through Gazebo's pose service at 5 Hz. It has
no dynamic collision body. This is a reproducible CV stimulus, not a car model.
"""
import argparse
import json
import math
import os
import subprocess
import time
from pathlib import Path

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--world',choices=('field','urban','landing'),required=True)
parser.add_argument('--seed',type=int,default=7)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args();started=time.monotonic();phase=(args.seed%20)/20
args.output.parent.mkdir(parents=True,exist_ok=True)
with args.output.open('w') as output:
    while True:
        elapsed=time.monotonic()-started
        # Triangle wave along a free corridor: nominal 0.75 m/s, fixed end reversals.
        distance=(elapsed*.75+phase*40)%80
        x=-20+distance if distance<40 else 60-distance
        pose=f'name: "follow_target" position {{x: {x:.6f} y: 12 z: 10}} orientation {{w: 1}}'
        try:
            result=subprocess.run(['gz','service','-s',f'/world/{args.world}/set_pose','--reqtype','gz.msgs.Pose',
                '--reptype','gz.msgs.Boolean','--timeout','100','--req',pose],capture_output=True,text=True,timeout=.3)
            output.write(json.dumps(dict(clock_domain='driver_process_monotonic',elapsed_s=elapsed,
                world_enu_m=[x,12,10],service_ok=result.returncode==0 and 'true' in result.stdout))+'\n');output.flush()
        except subprocess.TimeoutExpired:
            pass
        time.sleep(.2)
