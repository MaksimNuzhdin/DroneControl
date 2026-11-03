"""Explicit SIM-only supervisor entrypoint."""
import argparse
import json
from dronecontrol.domain import ROOT
from dronecontrol.simulation import SimulationController
import requests

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('action',choices=('start','stop','status'))
parser.add_argument('--world',choices=('field','urban','landing'),default='field')
parser.add_argument('--seed',type=int,default=7)
parser.add_argument('--gui',action='store_true')
parser.add_argument('--sitl-only',action='store_true',help='Real ArduPilot internal physics, NO rendered camera; does not satisfy A02')
args=parser.parse_args()
def notify(event):
    token=ROOT/'runtime/companion-token'
    if token.exists():
        try:
            r=requests.post('http://127.0.0.1:8767/operations/simulation_event',json={'event':event},headers={'X-Companion-Token':token.read_text()},timeout=1)
            r.raise_for_status()
        except requests.ConnectionError:
            pass
controller=SimulationController(ROOT/'runtime/sim',notify)
if args.action=='start':
    result=controller.start(args.world,args.seed,not args.gui,args.sitl_only)
elif args.action=='stop':
    result=controller.stop()
else:
    result=controller.status()
print(json.dumps(result,indent=2))
