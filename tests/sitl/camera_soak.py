"""Read-only real rendered camera/queue/companion resource measurement."""
import argparse
import json
import os
import hashlib
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
import requests
from dronecontrol.domain import ROOT
from dronecontrol.processes import ProcessGroup

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--duration',type=float,default=600)
p.add_argument('--warmup',type=float,default=60)
p.add_argument('--mixed',action='store_true',help='Require 30 min, one companion session, recording and multiple task kinds')
p.add_argument('--output',type=Path,default=Path('artifacts/gazebo-camera-soak.json'))
a=p.parse_args()
scenario=json.loads((ROOT/'runtime/sim/scenario.json').read_text())
parameter_file=ROOT/'simulation/sitl.parm';world_file=ROOT/'simulation/worlds'/(scenario['world']+'.sdf')
rate=int(next(line.split()[1] for line in parameter_file.read_text().splitlines() if line.startswith('SCHED_LOOP_RATE ')))
step=float(ET.parse(world_file).find('world/physics/max_step_size').text)
reference_profile=dict(fc_scheduler_hz=rate,physics_hz=round(1/step),
    parameter_sha256=hashlib.sha256(parameter_file.read_bytes()).hexdigest(),world_sha256=hashlib.sha256(world_file.read_bytes()).hexdigest(),
    app_revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip())
base='http://127.0.0.1:8766';rows=[];failures=[];started=time.monotonic()
last_progress=started
cpu_previous={}
def resources(now):
    result={}
    for folder in ('runtime/app','runtime/sim/children'):
        for process in ProcessGroup(ROOT/folder).status():
            if not process['alive']:continue
            try:
                pid=process['pid'];key=(pid,process['identity'])
                stat=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()
                ticks=int(stat[11])+int(stat[12]);rss=int(Path(f'/proc/{pid}/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')/1024**2
                previous=cpu_previous.get(key);cpu_previous[key]=(now,ticks)
                cpu=(ticks-previous[1])/os.sysconf('SC_CLK_TCK')/(now-previous[0])*100 if previous and now>previous[0] else None
                result[process['name']]=dict(pid=pid,identity=process['identity'],rss_mb=rss,cpu_percent=cpu)
            except (OSError,ValueError,IndexError):pass
    return result
while time.monotonic()-started<a.warmup+a.duration:
    began=time.monotonic()
    try:
        sim=requests.get(base+'/api/v1/sim/status',timeout=2).json()
        camera=requests.get(base+'/api/status',timeout=2).json()
        state=requests.get(base+'/api/v1/drone/state',timeout=2).json()
        if began-started>=a.warmup:
            rows.append(dict(elapsed_s=began-started,camera=sim['camera'],rtf=sim['real_time_factor'],
                preview_fps=camera.get('preview_fps'),capture_fps=camera.get('capture_fps'),
                recording=bool(camera.get('recording')),companion=state['companion'],authority=state['authority']['source'],
                source_fresh=sim['camera']['frame_age_ms'] is not None and sim['camera']['frame_age_ms']<=500,
                task=state['task'],world=sim['scenario'],telemetry=state['telemetry'],resources=resources(began)))
    except (requests.RequestException,ValueError,KeyError) as exc:
        if began-started>=a.warmup:failures.append(dict(elapsed_s=began-started,error=str(exc)))
    if began-last_progress>=30:
        last_progress=began
        progress=dict(elapsed_s=began-started,measurement_s=max(0,began-started-a.warmup),samples=len(rows),api_errors=len(failures))
        if rows:
            progress.update(source_fps_mean=float(np.mean([r['camera']['source_fps'] for r in rows])),
                rtf_mean=float(np.mean([r['rtf'] for r in rows if r['rtf'] is not None])),
                queue_max=max(r['camera']['queue_size'] for r in rows),resources=rows[-1]['resources'])
        a.output.parent.mkdir(exist_ok=True,parents=True)
        temporary=a.output.with_suffix('.progress.tmp');temporary.write_text(json.dumps(progress,indent=2));temporary.replace(a.output.with_suffix('.progress.json'))
    time.sleep(max(.01,.5-(time.monotonic()-began)))

def mean(key):
    values=[r[key] for r in rows if isinstance(r[key],(float,int))]
    return float(np.mean(values)) if values else None

rss=[r['companion']['rss_mb'] for r in rows]
source=[r['camera']['source_fps'] for r in rows]
metrics=dict(source_fps_mean=float(np.mean(source)) if source else None,preview_fps_mean=mean('preview_fps'),rtf_mean=mean('rtf'),
    queue_max=max((r['camera']['queue_size'] for r in rows),default=None),
    rss_start_mb=float(np.median(rss[:min(20,len(rss))])) if rss else None,
    rss_end_mb=float(np.median(rss[-20:])) if rss else None,
    companion_loop_hz_p05=float(np.percentile([r['companion']['loop_hz'] for r in rows],5)) if rows else None)
metrics['rss_growth_pct']=(metrics['rss_end_mb']/metrics['rss_start_mb']-1)*100 if rss else None
metrics['fresh_frame_fraction']=float(np.mean([r['source_fresh'] for r in rows])) if rows else 0
checks=dict(source_fps=bool(source and metrics['source_fps_mean']>=25),preview_fps=bool(rows and (metrics['preview_fps_mean'] or 0)>=12),
    real_time_factor=bool(rows and (metrics['rtf_mean'] or 0)>=.9),bounded_queue=bool(rows and metrics['queue_max']<=1),
    bounded_rss=bool(rss and metrics['rss_growth_pct']<=20),available=not failures,
    real_rendering=bool(rows and all(not r['world']['sitl_only'] for r in rows)),fresh_frames=metrics['fresh_frame_fraction']>=.99)
metrics.update(recorded_samples=sum(r.get('recording',False) for r in rows),task_kinds=sorted({r['task']['kind'] for r in rows if r['task']}),companion_sessions=len({r['companion']['session_id'] for r in rows}))
process_metrics={}
for name in sorted({name for row in rows for name in row['resources']}):
    values=[row['resources'][name] for row in rows if name in row['resources']]
    first=float(np.median([v['rss_mb'] for v in values[:20]]));last=float(np.median([v['rss_mb'] for v in values[-20:]]))
    cpus=[v['cpu_percent'] for v in values if v['cpu_percent'] is not None]
    process_metrics[name]=dict(rss_start_mb=first,rss_end_mb=last,rss_growth_pct=(last/first-1)*100,
        process_generations=len({(v['pid'],v['identity']) for v in values}),cpu_percent_mean=float(np.mean(cpus)) if cpus else None)
metrics['processes']=process_metrics
if a.mixed:
    checks.update(duration=a.duration>=1800,continuous_companion=metrics['companion_sessions']==1,mixed_tasks=len(metrics['task_kinds'])>=2,recording=metrics['recorded_samples']>=20)
    checks['bounded_process_memory']=all(name in process_metrics and process_metrics[name]['process_generations']==1 and process_metrics[name]['rss_growth_pct']<=20 for name in ('companion','ground','gazebo','sitl'))
result=dict(mixed=a.mixed,result='PASS' if all(checks.values()) else 'FAIL',duration_s=a.duration,warmup_s=a.warmup,scenario=scenario,reference_profile=reference_profile,metrics=metrics,checks=checks,failures=failures,samples=rows)
a.output.parent.mkdir(exist_ok=True,parents=True);a.output.write_text(json.dumps(result,indent=2))
print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))
if result['result']!='PASS':raise SystemExit(1)
