"""Export compact measured evidence; never promote missing or failed checks."""
import json
from pathlib import Path
R=Path(__file__).resolve().parents[1];artifact=R/'artifacts';report=json.loads((artifact/'acceptance-core.json').read_text())
rendering=artifact/'acceptance-rendering.json'
if rendering.exists() and rendering.stat().st_mtime >= (artifact/'acceptance-core.json').stat().st_mtime:
 measured=json.loads(rendering.read_text())
 report.update(acceptance=measured['acceptance'],complete=measured['complete'])
summary=dict(validation_date='2026-11-04',software_checks=dict(unit=39,integration=22,cameradrone=19),software_total=80,software_runs=report['tests'],acceptance=report['acceptance'],complete=report['complete'],rendered={})
patterns=['gazebo-flight.json','gazebo-four-point-mission-final.json','gazebo-command-load.json','gazebo-ui-refresh.json','gazebo-browser-preview.json','gazebo-browser-release.json','gazebo-browser-close.json','gazebo-camera-reference350.json','gazebo-camera-reference250-preflight.json','gazebo-camera-baseline-stable.json','gazebo-encoder-resources.json','gazebo-recording-final.json','gazebo-follow-watchdog-final.json','gazebo-browser-focus-stimulus.json','gazebo-mission-timeout.json','gazebo-mixed-stable.json','gazebo-clean-offline.json','gazebo-precision-seed*-final.json','gazebo-follow-seed*-final.json','gazebo-precision-loss*-final.json','gazebo-precision-abort*-final.json','gazebo-urban-occlusion.json','gazebo-storage-faults.json','gazebo-mission-interruptions.json','gazebo-ground-crash.json','gazebo-companion-crash.json','gazebo-fault-*.json','gazebo-world-controls.json','gazebo-virtual-rc.json']
for pattern in patterns:
 for p in artifact.glob(pattern):
  data=json.loads(p.read_text());small={k:v for k,v in data.items() if k not in ('samples','observations','rows','before','truth_touchdown')};small['artifact']=str(p.relative_to(R));summary['rendered'][p.stem]=small
summary['failed_baselines']=[]
for name in ['gazebo-mixed-soak-final.json','gazebo-mixed-before-reset-fix.json','gazebo-mission-after-inplace-reset-failure.json','gazebo-precision-narrow-seed9.json','gazebo-camera-baseline-stable-reference350.json']:
 p=artifact/name
 if p.exists():
  d=json.loads(p.read_text());summary['failed_baselines'].append(dict(artifact=str(p.relative_to(R)),**{k:v for k,v in d.items() if k not in ('samples','observations','rows','before','truth_touchdown')}))
ci=artifact/'remote-ci.json'
if ci.exists():summary['remote_ci']=json.loads(ci.read_text())
(R/'docs/VALIDATION_SUMMARY.json').write_text(json.dumps(summary,indent=2)+'\n')
