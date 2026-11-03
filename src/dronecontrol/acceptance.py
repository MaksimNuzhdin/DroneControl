"""Evidence runner. Core tests never substitute for rendered flight acceptance."""
import json
import os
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
            runs.append(dict(name=name,result='PASS' if result.returncode==0 else 'FAIL',exit_code=result.returncode,artifact=str(log.relative_to(ROOT))))
    ledger={key:dict(criterion=value,result='NOT RUN',reason='Full acceptance requires its real scenario and measured evidence') for key,value in CRITERIA.items()}
    for key in ('A01','A02','A03','A08','A09','A11','A14'):
        ledger[key].update(result='BLOCKED',reason='Gazebo Harmonic and a validated renderer are unavailable on the implementation host')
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
    rc=evidence('sitl-virtual-rc.json')
    if rc and rc.get('result')=='PASS' and core and core['result']=='PASS':
        ledger['A06'].update(result='PASS',reason='Client conflict tests plus real FC-observed independent virtual-RC LOITER takeover and 10 s without GUIDED restoration; physical receiver NOT RUN',artifact='artifacts/sitl-virtual-rc.json')
    flight=evidence('sitl-tuned-flight.json')
    if flight and flight.get('result')=='FAIL':
        ledger['A05'].update(result='FAIL',reason='Internal-physics stop-response check failed the 3 s threshold; TTL revocation passes; rendered FIELD not run',artifact='artifacts/sitl-tuned-flight.json')
    mission=evidence('sitl-four-point-mission-confirmed-auto.json')
    if mission and mission.get('result')=='PASS':
        ledger['A07'].update(reason='Real internal-physics four-point mission, RTL and observed landing/disarm PASS; rendered accuracy/contact/pause/cancel acceptance remains',artifact='artifacts/sitl-four-point-mission-confirmed-auto.json')
    crash=evidence('sitl-companion-crash.json')
    if crash and crash.get('result')=='PASS':
        ledger['A12'].update(reason='Real FC GCS failsafe after companion shutdown observed through independent receiver; full GPS/EKF/battery/disk/video/pause failure matrix remains',artifact='artifacts/sitl-companion-crash.json')
    report=dict(suite=suite,elapsed_s=time.monotonic()-started,tests=runs,acceptance=ledger,
                complete=all(row['result']=='PASS' for row in ledger.values()),
                note='Core suite passing is not full P0/P1 acceptance. Rendering suite currently reports missing evidence and exits 2.')
    path=directory/('acceptance-'+suite+'.json');path.write_text(json.dumps(report,indent=2))
    print(json.dumps(dict(suite=suite,tests=runs,complete=report['complete'],report=str(path)),indent=2))
    if any(row['result']=='FAIL' for row in runs):raise SystemExit(1)
    if suite=='rendering':raise SystemExit(2)
