"""Summarize measured artifacts without upgrading unrun rendered acceptance."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
paths=['acceptance-core.json','sitl-four-point-mission-confirmed-auto.json','sitl-stable-flight-final.json','sitl-tuned-flight.json','sitl-virtual-rc.json']
rows=[]
for name in paths:
    path=ROOT/'artifacts'/name
    if path.exists():
        data=json.loads(path.read_text())
        rows.append(dict(artifact=name,result=data.get('result'),tests=data.get('tests'),reason=data.get('reason'),complete=data.get('complete')))
print(json.dumps(rows,indent=2))
