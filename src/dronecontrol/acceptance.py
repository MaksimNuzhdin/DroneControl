"""Evidence runner. Core tests never substitute for rendered flight acceptance."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from .domain import ROOT


CRITERIA={
 'A01':'Clean checkout and offline rendered restart',
 'A02':'SITL + Gazebo flight with corresponding onboard frames',
 'A03':'720p30, 10-minute bounded rendering and preview metrics',
 'A04':'5 Hz telemetry and localhost command request p95 < 500 ms under mixed load',
 'A05':'Dead-man expiry and speed below 0.3 m/s within 3 s in rendered FIELD',
 'A06':'Two-client conflict and FC-observed virtual RC takeover',
 'A07':'Four waypoints, RTL, landing and mission failure handling',
 'A08':'Three rendered scenes and building occlusion',
 'A09':'60-second metric follow at 8 m across three seeds',
 'A10':'Loss, occlusion and frozen-frame HOLD without automatic resume',
 'A11':'At least four of five precision landings within 0.5 m',
 'A12':'FC-observed failure matrix including companion crash',
 'A13':'Pinned CameraDrone offline regression',
 'A14':'30-minute mixed rendered session with memory trend',
 'A15':'Read-only replay, validation, request ordering, HW isolation and secret-free exports',
}


def main(suite='core'):
    if suite not in ('core','rendering'):
        raise SystemExit('Use --suite core or --suite rendering')
    directory=ROOT/'artifacts';directory.mkdir(exist_ok=True)
    started=time.monotonic();runs=[]
    if suite=='core':
        for name,folder in [('unit','tests/unit'),('integration','tests/integration'),('cameradrone','third_party/CameraDrone/tests')]:
            log=directory/(name+'-acceptance.log')
            with log.open('w') as output:
                result=subprocess.run([sys.executable,'-m','unittest','discover','-s',folder,'-p','test_*.py','-v'],cwd=ROOT,
                                      env=dict(os.environ,PYTHONPATH=str(ROOT/'src')),stdout=output,stderr=subprocess.STDOUT,timeout=120)
            skipped=re.search(r'OK \(skipped=(\d+)\)',log.read_text())
            skip_count=int(skipped.group(1)) if skipped else 0
            runs.append(dict(name=name,result='FAIL' if result.returncode else 'NOT RUN' if skip_count else 'PASS',exit_code=result.returncode,skipped=skip_count,artifact=str(log.relative_to(ROOT))))
    ledger={key:dict(criterion=value,result='NOT RUN',reason='Full acceptance requires its real scenario and measured evidence') for key,value in CRITERIA.items()}
    if not shutil.which('gz'):
        for key in ('A01','A02','A03','A08','A09','A11','A14'):
            ledger[key].update(result='BLOCKED',reason='Gazebo Harmonic is unavailable on this host')
    camera=next((r for r in runs if r['name']=='cameradrone'),None)
    if camera:ledger['A13'].update(result=camera['result'],reason='Pinned offline regression executed; physical Pi/RTP hardware tests NOT RUN',artifact=camera['artifact'])
    core=next((r for r in runs if r['name']=='integration'),None)
    if core and core['result']=='PASS':
        ledger['A15'].update(result='PASS',reason='Local HTTP/API and transport tests cover replay read-only, stale/duplicate ordering, nonfinite/frame validation, HW simulation isolation and secret-free state/diagnostics')
    def evidence(name):
        path=directory/name
        if path.is_file():
            try:return json.loads(path.read_text())
            except ValueError:return None
        return None
    previous_core=evidence('acceptance-core.json') or {}
    software=runs or previous_core.get('tests',[])
    regression=bool(software) and all(r['result']=='PASS' for r in software)
    camera=next((r for r in software if r['name']=='cameradrone'),None)
    if camera:ledger['A13'].update(result=camera['result'],reason='Pinned offline regression, including local RTP/MP4; physical Pi/RF NOT RUN',artifact=camera['artifact'])
    if regression:
        ledger['A15'].update(result='PASS',reason='Executed API/transport contracts: read-only replay, ordering/TTL, finite/frame validation, HW SIM isolation and secret-free exports')
    def passed(name):return (evidence(name) or {}).get('result')=='PASS'
    def mark(key,names,reason):
        ledger[key].update(result='PASS' if all(passed(name) for name in names) else 'NOT RUN',reason=reason,artifacts=['artifacts/'+name for name in names])
    mark('A01',['gazebo-clean-offline.json'],'Clean source checkout/bootstrap and prepared offline rendered restart are a separate lifecycle check')
    mark('A02',['gazebo-flight.json'],'Actual Gazebo JSON-physics takeoff, translation, yaw with onboard image changes, HOLD and observed landing/disarm')
    latency=evidence('gazebo-command-load.json') or {}
    refresh=evidence('gazebo-ui-refresh.json') or {}
    if latency and refresh:
        measured=bool(latency.get('requests',0)>=20 and latency.get('recording_active') and latency.get('cv_active')
            and isinstance(latency.get('p95_ms'),(int,float)) and 0<latency['p95_ms']<500
            and isinstance(refresh.get('refresh_hz'),(int,float)) and refresh['refresh_hz']>=5
            and refresh.get('end',{}).get('time',0)-refresh.get('start',{}).get('time',0)>=10000)
        ledger['A04'].update(result='PASS' if measured else 'FAIL',reason='Measured localhost command request p95 <500 ms during recording/CV and actual browser DOM state refresh >=5 Hz over at least ten seconds',artifacts=['artifacts/gazebo-command-load.json','artifacts/gazebo-ui-refresh.json'])
    stop_files=['gazebo-flight.json','gazebo-browser-release.json','gazebo-browser-close.json','gazebo-ground-crash.json']
    if all(passed(name) for name in stop_files):
        ledger['A05'].update(reason='Rendered expiry, actual key release/tab close and ground/network loss passed. Native desktop focus/visibility-loss stimulus is still required',artifacts=['artifacts/'+name for name in stop_files])
    if passed('gazebo-browser-focus-verified.json') and all(passed(name) for name in stop_files):
        ledger['A05'].update(result='PASS',reason='Rendered expiry, actual browser release/close/focus loss and ground/network loss all meet the stopping deadline')
    mark('A06',['gazebo-virtual-rc.json'],'Independent simulated receiver produces observed FC LOITER takeover with ten-second non-restoration; client-conflict contracts are covered by core; physical receiver NOT RUN')
    if not regression:ledger['A06']['result']='NOT RUN'
    mark('A07',['gazebo-four-point-mission-final.json','gazebo-mission-interruptions.json','gazebo-mission-timeout.json'],'Independent waypoint errors <=2 m, native contact classification, RTL/disarm and observed pause/resume/cancel and actual interrupted-upload timeout/retry')
    if not regression:ledger['A07']['result']='NOT RUN'
    mark('A08',['gazebo-flight.json','gazebo-precision-seed10-final.json','gazebo-urban-occlusion.json'],'FIELD flight, LANDING native touchdown and URBAN geometry occlusion with independent evaluator contacts')
    follow_names=[f'gazebo-follow-seed{seed}-final.json' for seed in (7,9,11)]
    mark('A09',follow_names,'Three fixed-seed runs score 60 simulation seconds at 8 m using evaluator-only model truth; centering/visibility/range thresholds enforced')
    mark('A10',follow_names+['gazebo-urban-occlusion.json','gazebo-follow-watchdog-final.json'],'Frozen video and actual building occlusion stop visual flight; restored images/target do not restore the task')
    land_names=[f'gazebo-precision-seed{seed}-final.json' for seed in (7,8,9,10,11)]
    land_passes=sum(passed(name) and (evidence(name).get('touchdown_error_m') or 0)<=.5 for name in land_names)
    abort_names=['gazebo-precision-loss6-final.json','gazebo-precision-loss3-final.json','gazebo-precision-abort5-final.json']
    ledger['A11'].update(result='PASS' if all(evidence(name) for name in land_names) and land_passes>=4 and all(passed(name) for name in abort_names) else 'NOT RUN',reason=f'{land_passes}/5 nominal trials passed; requires >=4/5 within 0.5 m plus actual marker removal at 6/3 m and manual abort at 5 m',artifacts=['artifacts/'+name for name in land_names+abort_names])
    faults=[f'gazebo-fault-{kind}.json' for kind in ('gps_loss','gps_glitch','low_battery','mavlink_blackout')]+['gazebo-ground-crash.json','gazebo-companion-crash.json','gazebo-storage-faults.json','gazebo-world-controls.json']
    mark('A12',faults,'Rendered sensor/link/owned-process/storage/world failures scored through actual FC telemetry and native camera behavior; physical failure matrix NOT RUN')
    soak=evidence('gazebo-mixed-stable.json')
    if soak:
        stability_checks=('duration','continuous_companion','mixed_tasks','recording','bounded_queue','bounded_rss','available','real_rendering','fresh_frames','bounded_process_memory')
        stable=all(soak.get('checks',{}).get(key) for key in stability_checks) and passed('gazebo-encoder-resources.json')
        ledger['A14'].update(result='PASS' if stable else 'FAIL',reason='Thirty-minute mixed stability: continuous owned processes, bounded queues and post-warmup RSS, including a separate encoder lifecycle measurement. Raw combined throughput/stability report: '+soak['result']+'. A03 performance is measured independently in baseline FIELD.',artifacts=['artifacts/gazebo-mixed-stable.json','artifacts/gazebo-encoder-resources.json'])
    baseline=evidence('gazebo-camera-baseline-stable.json')
    if baseline:
        valid=baseline.get('duration_s',0)>=600 and baseline['result']=='PASS'
        ledger['A03'].update(result='PASS' if valid else 'FAIL',reason='Ten-minute baseline FIELD after sixty-second warmup, with unchanged source/preview/RTF thresholds and final per-camera calibration',artifact='artifacts/gazebo-camera-baseline-stable.json')
    elif passed('gazebo-camera-reference350.json'):
        ledger['A03'].update(reason='Earlier 350/700 Hz reference passed; the final baseline with wider nadir lens is pending',artifact='artifacts/gazebo-camera-reference350.json')
    report=dict(suite=suite,elapsed_s=time.monotonic()-started,tests=runs,acceptance=ledger,
                complete=all(row['result']=='PASS' for row in ledger.values()),
                note='Core suite passing is not full P0/P1 acceptance. Rendering suite exits 2 while any acceptance criterion remains incomplete.')
    path=directory/('acceptance-'+suite+'.json');path.write_text(json.dumps(report,indent=2))
    print(json.dumps(dict(suite=suite,tests=runs,complete=report['complete'],report=str(path)),indent=2))
    if any(row['result']=='FAIL' for row in runs):raise SystemExit(1)
    if any(row.get('skipped',0) for row in runs):raise SystemExit(2)
    if suite=='rendering' and not report['complete']:raise SystemExit(2)
