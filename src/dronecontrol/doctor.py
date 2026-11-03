"""Read-only environment diagnostics with explicit full-simulation readiness."""
import importlib.metadata
import importlib.util
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from .domain import ROOT


def report():
    checks=[]
    def add(name,passed,detail,required=True):
        checks.append(dict(name=name,status='PASS' if passed else 'BLOCKED' if required else 'NOT RUN',detail=detail,required=required))
    for package in ('Flask','requests','numpy','pymavlink','pyserial'):
        try:
            version=importlib.metadata.version(package)
            add(package,True,version)
        except importlib.metadata.PackageNotFoundError:
            add(package,False,'Install requirements.lock in .venv')
    add('CameraDrone',(ROOT/'third_party/CameraDrone/camera_app/host.py').is_file(),'Pinned SHA: 91151b2f19697fa2530e5819f53b52bb7f95db7a')
    add('CMake',bool(shutil.which('cmake')),'Required to build the pinned Gazebo plugin')
    add('Gazebo Harmonic',bool(shutil.which('gz')),'Requires gz-sim8, gz-transport13, gz-msgs10 and Python transport bindings')
    bindings=subprocess.run([sys.executable,'-c',
        'from gz.transport13 import Node; from gz.msgs10.image_pb2 import Image; print("Gazebo Python imports: OK")'],
        capture_output=True,text=True,timeout=10)
    add('Gazebo Python bindings',bindings.returncode==0,
        (bindings.stdout if bindings.returncode==0 else bindings.stderr)[-2000:].strip())
    add('GPU device',Path('/dev/dri').exists(),'Device presence is not proof of a working renderer',required=False)
    renderer=shutil.which('glxinfo')
    probe=subprocess.run([renderer,'-B'],capture_output=True,text=True,timeout=5) if renderer else None
    add('Renderer probe',bool(probe and probe.returncode==0),probe.stdout[-2000:] if probe else 'glxinfo not installed; EGL/Gazebo rendering not verified')
    add('Gazebo plugin',(ROOT/'third_party/ardupilot_gazebo/build/libArduPilotPlugin.so').is_file(),'Build pinned ardupilot_gazebo')
    binary=Path(os.environ.get('DRONECONTROL_SITL',str(ROOT/'third_party/ardupilot/build/sitl/bin/arducopter')))
    add('ArduCopter SITL',binary.is_file(),str(binary))
    for element in ('x264enc','h264parse','mp4mux','rtph264pay','avdec_h264','appsink'):
        command=shutil.which('gst-inspect-1.0')
        found=bool(command and subprocess.run([command,element],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0)
        add('GStreamer '+element,found,'Required for recording / optional RTP',required=element in ('x264enc','h264parse','mp4mux'))
    for port,udp in [(8766,False),(8767,False),(14550,True),(14551,True)]:
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM if udp else socket.SOCK_STREAM) as sock:
                if not udp:sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                sock.bind(('127.0.0.1',port))
            add(f'Port {port}',True,'Available')
        except OSError as exc:
            add(f'Port {port}',False,str(exc))
    for world in ('field','urban','landing'):
        add('World '+world,(ROOT/'simulation/worlds'/(world+'.sdf')).is_file(),'Local SDF assets')
    return dict(os=platform.platform(),python=platform.python_version(),cpu=platform.processor(),
                memory=Path('/proc/meminfo').read_text().splitlines()[0],checks=checks,
                full_simulation_ready=all(c['status']=='PASS' for c in checks if c['required']))


def main():
    result=report()
    print(json.dumps(result,indent=2))
    (ROOT/'artifacts').mkdir(exist_ok=True)
    (ROOT/'artifacts/doctor.json').write_text(json.dumps(result,indent=2))
    if not result['full_simulation_ready']:
        raise SystemExit(2)
