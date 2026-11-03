"""Persistent simulation parent: ArduPilot intentionally exits if its parent dies."""
import argparse
import signal
import time
from pathlib import Path
from .simulation import SimulationController


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory',type=Path,required=True)
    parser.add_argument('--world',choices=('field','urban','landing'),required=True)
    parser.add_argument('--seed',type=int,default=7)
    parser.add_argument('--gui',action='store_true')
    parser.add_argument('--sitl-only',action='store_true')
    args=parser.parse_args()
    controller=SimulationController(args.directory,worker=True)
    def stop(signum,frame):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    try:
        controller.launch_children(args.world,args.seed,not args.gui,args.sitl_only)
        while True:
            if not controller.status()['running']:
                raise RuntimeError('An owned simulator process exited; inspect child logs')
            time.sleep(.2)
    except KeyboardInterrupt:
        pass
    finally:
        controller.stop()


if __name__=='__main__':main()
