"""Prepare immutable upstream revisions and the reviewed CameraDrone patch."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--sitl',action='store_true',help='Build the pinned ArduCopter without requiring Gazebo')
parser.add_argument('--simulation',action='store_true',help='Download and build pinned SITL and Gazebo plugin; requires system dependencies')
args=parser.parse_args()
lock=json.loads((ROOT/'dependencies.lock.json').read_text())

def run(argv,cwd=ROOT):
    subprocess.run(argv,cwd=cwd,check=True)

def prepare(name):
    entry=lock[name]
    path=ROOT/'third_party'/name
    if not (path/'.git').exists():
        run(['git','clone',entry['url'],str(path)])
    head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=path,text=True).strip()
    if head!=entry['sha']:
        dirty=subprocess.check_output(['git','status','--porcelain'],cwd=path,text=True)
        if dirty:
            raise SystemExit(f'{name} has local changes. Preserve them before changing dependency revision.')
        run(['git','fetch','origin',entry['sha']],path)
        run(['git','checkout','--detach',entry['sha']],path)
    return path

camera=prepare('CameraDrone')
patch=ROOT/'patches/cameradrone-external-source.patch'
if subprocess.run(['git','apply','--reverse','--check',str(patch)],cwd=camera,capture_output=True).returncode:
    run(['git','apply','--check',str(patch)],camera)
    run(['git','apply',str(patch)],camera)
if args.simulation or args.sitl:
    autopilot=prepare('ardupilot')
    # SITL needs these two modules. Do not fetch unrelated embedded RTOS / DDS
    # source trees when preparing the explicitly selected simulator target.
    run(['git','submodule','update','--init','--recursive','--','modules/mavlink','modules/gtest'],autopilot)
    run([sys.executable,'waf','configure','--board','sitl'],autopilot)
    run([sys.executable,'waf','copter','-j4'],autopilot)
if args.simulation:
    plugin=prepare('ardupilot_gazebo')
    run(['cmake','-S',str(plugin),'-B',str(plugin/'build'),'-DCMAKE_BUILD_TYPE=RelWithDebInfo'])
    run(['cmake','--build',str(plugin/'build'),'-j4'])
print('Pinned dependencies are ready; no physical camera or flight controller was contacted.')
