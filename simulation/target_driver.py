"""SIM-only target motion and world statistics, isolated from flight logic.

A persistent transport node moves the visual fiducial at 0.75 m/s of simulation
 time. Ground truth is written only for evaluation; the controller reads pixels.
"""
import argparse
import json
import threading
import time
from pathlib import Path
from gz.transport13 import Node
from gz.msgs10.pose_pb2 import Pose
from gz.msgs10.boolean_pb2 import Boolean
from gz.msgs10.world_stats_pb2 import WorldStatistics

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--world',choices=('field','urban','landing'),required=True)
parser.add_argument('--seed',type=int,default=7)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
node=Node()
lock=threading.Lock()
statistics={}
def on_stats(msg):
    with lock:
        statistics.update(simulation_time_s=msg.sim_time.sec+msg.sim_time.nsec/1e9,
            real_time_factor=msg.real_time_factor,paused=msg.paused,received_at=time.monotonic())
node.subscribe(WorldStatistics,f'/world/{args.world}/stats',on_stats)
args.output.parent.mkdir(parents=True,exist_ok=True)
metrics=args.output.parent/'world-metrics.json'
phase=((args.seed-7)%5)*.4
last_time=None;motion_elapsed=0.;reset_id=None
with args.output.open('w') as output:
    while True:
        began=time.monotonic()
        with lock:
            current=dict(statistics)
        elapsed=current.get('simulation_time_s')
        if elapsed is not None and elapsed != last_time and not current.get('paused'):
            control={}
            try:
                control=json.loads((args.output.parent/'target-control.json').read_text())
            except (OSError,ValueError):
                pass
            if control.get('reset_id')!=reset_id:
                reset_id=control.get('reset_id');motion_elapsed=0.
            enabled=control.get('motion_enabled',True) is True
            if last_time is not None and elapsed>=last_time and enabled:
                motion_elapsed+=elapsed-last_time
            distance=(motion_elapsed*.75)%120
            y=12+(distance if distance<60 else 120-distance)
            x=phase
            if args.world=='urban' and control.get('trajectory')=='occlusion':
                x=-28.;y=20+(distance if distance<60 else 120-distance)
            pose=Pose(name='follow_target')
            pose.position.x=x;pose.position.y=y;pose.position.z=10
            pose.orientation.w=1
            ok,response=node.request(f'/world/{args.world}/set_pose',pose,Pose,Boolean,1000)
            current.update(target_service_ok=bool(ok and response.data),target_motion_enabled=enabled,target_motion_time_s=motion_elapsed)
            output.write(json.dumps(dict(clock_domain='simulation',elapsed_s=elapsed,
                world_enu_m=[x,y,10],service_ok=current['target_service_ok']))+'\n')
            output.flush()
            last_time=elapsed
        if current:
            temporary=metrics.with_suffix('.tmp')
            temporary.write_text(json.dumps(current))
            temporary.replace(metrics)
        time.sleep(max(.01,.2-(time.monotonic()-began)))
