"""Start/stop owned local service processes with protocol readiness checks."""
import argparse
import os
import secrets
import sys
import time
from pathlib import Path
import requests
from .domain import ROOT
from .processes import ProcessGroup, check_port


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('start','stop','status'))
    args=parser.parse_args()
    directory=ROOT/'runtime'
    group=ProcessGroup(directory/'app')
    if args.action=='stop':
        print(group.stop())
        return
    if args.action=='status':
        print(group.status())
        return
    for port in (8766,8767):
        check_port(port)
    token_path=directory/'companion-token'
    if not token_path.exists():
        token_path.write_text(secrets.token_urlsafe(32))
        token_path.chmod(0o600)
    env=dict(os.environ,PYTHONPATH=str(ROOT/'src'),GZ_PARTITION='dronecontrol')
    try:
        for name,port in [('companion',8767),('ground',8766)]:
            group.start(name,[sys.executable,'-m','dronecontrol',name,'--directory',str(directory)],str(ROOT),env)
            deadline=time.monotonic()+15
            ready=False
            while time.monotonic()<deadline:
                try:
                    path='/state' if name=='companion' else '/api/v1/drone/health'
                    with requests.get(f'http://127.0.0.1:{port}'+path,headers={'X-Companion-Token':token_path.read_text()},timeout=.5) as response:
                        if response.ok:
                            ready=True
                            break
                except requests.RequestException:
                    pass
                if not next(row for row in group.status() if row['name']==name)['alive']:
                    break
                time.sleep(.1)
            if not ready:
                raise RuntimeError(f'{name} did not become ready; inspect runtime/app/{name}.log')
    except Exception:
        group.stop()
        raise
    print('DroneControl is ready at http://127.0.0.1:8766/ (SIM; disconnected; no automatic arm or takeoff)')


if __name__=='__main__':
    main()
