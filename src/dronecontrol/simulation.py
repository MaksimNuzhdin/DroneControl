"""Local simulation lifecycle. This module is never imported by vision control."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from .domain import ROOT, Conflict, integer
from .processes import ProcessGroup, check_port


class SimulationController:
    def __init__(self,directory,notify=lambda event:None,worker=False):
        self.directory=Path(directory)
        self.worker=worker
        self.group=ProcessGroup(self.directory/'children' if worker else self.directory)
        self.notify=notify
        self.config_path=self.directory/'scenario.json'

    def status(self):
        config=json.loads(self.config_path.read_text()) if self.config_path.exists() else None
        processes=self.group.status()
        if not self.worker:
            processes+=ProcessGroup(self.directory/'children').status()
        metrics={}
        try:
            metrics=json.loads((self.directory/'world-metrics.json').read_text())
            if time.monotonic()-metrics.get('received_at',0)>2:
                metrics={}
        except (OSError,ValueError):
            pass
        return dict(scenario=config,processes=processes,running=any(row['name']=='sitl' and row['alive'] for row in processes) and all(row['alive'] for row in processes),
                    rendering_requested=bool(config and not config.get('sitl_only')),
                    real_time_factor=metrics.get('real_time_factor'),world_metrics=metrics)

    def launch_children(self,world='field',seed=7,headless=True,sitl_only=False):
        if world not in ('field','urban','landing') or not isinstance(headless,bool) or not isinstance(sitl_only,bool):
            raise ValueError('Choose field, urban or landing and boolean renderer options')
        integer(seed,'seed',0,2**31-1)
        if any(r['alive'] for r in self.group.status()):
            raise Conflict('Stop the current simulation before starting another scenario')
        binary=Path(os.environ.get('DRONECONTROL_SITL',str(ROOT/'third_party/ardupilot/build/sitl/bin/arducopter'))).resolve()
        if not binary.is_file():
            raise RuntimeError('ArduCopter binary missing; run bootstrap --simulation or set DRONECONTROL_SITL explicitly')
        if not sitl_only and not shutil.which('gz'):
            raise RuntimeError('Gazebo Harmonic is unavailable. SITL-only is an explicitly separate non-rendering test profile')
        # The companion deliberately owns 14550 while waiting for SITL.
        # SITL itself sends to these ports; its exclusive physics / serial ports must be free.
        check_port(9002,udp=True)
        check_port(5763)
        self.notify('reset')
        env=dict(os.environ)
        env['GZ_SIM_RESOURCE_PATH']=os.pathsep.join([str(ROOT/'simulation/models'),str(ROOT/'simulation/worlds'),
            str(ROOT/'third_party/ardupilot_gazebo/models'),str(ROOT/'third_party/ardupilot_gazebo/worlds')])
        env['GZ_SIM_SYSTEM_PLUGIN_PATH']=str(ROOT/'third_party/ardupilot_gazebo/build')
        env['GZ_PARTITION']='dronecontrol'
        env['GZ_IP']='127.0.0.1'
        env['GZ_TRANSPORT_RCVHWM']='2'
        env['GZ_TRANSPORT_SNDHWM']='2'
        home='-35.363261,149.165230,584,0'
        args=[str(binary),'--model','quad' if sitl_only else 'JSON','--speedup','1','--wipe','--home',home,
              '--serial0','udpclient:127.0.0.1:14550','--serial1','udpclient:127.0.0.1:14551',
              '--defaults',str(ROOT/'third_party/ardupilot/Tools/autotest/default_params/copter.parm')+','+str(ROOT/'simulation/sitl.parm'),'--sim-address','127.0.0.1']
        try:
            if not sitl_only:
                command=['gz','sim','-r','-v','3','--seed',str(seed)]
                if headless:
                    command+=['-s','--headless-rendering']
                command.append(str(ROOT/'simulation/worlds'/(world+'.sdf')))
                self.group.start('gazebo',command,str(self.directory),env)
            self.group.start('sitl',args,str(self.directory),env)
            if not sitl_only:
                self.group.start('target',[sys.executable,str(ROOT/'simulation/target_driver.py'),'--world',world,'--seed',str(seed),'--output',str(self.directory/'target-ground-truth.jsonl')],str(self.directory),env)
        except Exception:
            self.group.stop()
            raise
        self.config_path.write_text(json.dumps(dict(world=world,seed=seed,headless=headless,sitl_only=sitl_only),indent=2))
        return dict(state='starting',**self.status())

    def start(self,world='field',seed=7,headless=True,sitl_only=False):
        if world not in ('field','urban','landing') or not isinstance(headless,bool) or not isinstance(sitl_only,bool):
            raise ValueError('Invalid simulation profile')
        integer(seed,'seed',0,2**31-1)
        if any(row['alive'] for row in self.status()['processes']):
            raise Conflict('Stop the current simulation first')
        binary=Path(os.environ.get('DRONECONTROL_SITL',str(ROOT/'third_party/ardupilot/build/sitl/bin/arducopter')))
        if not binary.is_file():
            raise RuntimeError('Build the pinned SITL with scripts/build_sitl.sh')
        if not sitl_only and not shutil.which('gz'):
            raise RuntimeError('Gazebo Harmonic is unavailable; install the explicit system prerequisites first')
        self.notify('reset')
        (self.directory/'world-metrics.json').unlink(missing_ok=True)
        self.config_path.write_text(json.dumps(dict(world=world,seed=seed,headless=headless,sitl_only=sitl_only),indent=2))
        command=[sys.executable,'-m','dronecontrol.sim_worker','--world',world,'--seed',str(seed),'--directory',str(self.directory)]
        if sitl_only:command.append('--sitl-only')
        if not headless:command.append('--gui')
        self.group.start('supervisor',command,str(ROOT),dict(os.environ,PYTHONPATH=str(ROOT/'src')))
        return dict(state='starting',**self.status())

    def stop(self):
        self.notify('reset')
        result=self.group.stop()
        if not self.worker:
            ProcessGroup(self.directory/'children').stop()
        return result

    def _control(self,pause=False,reset=False):
        status=self.status()
        if not status['running'] or status['scenario']['sitl_only']:
            raise Conflict('A running Gazebo world is required')
        event='reset' if reset else 'pause' if pause else 'resume'
        self.notify(event)
        world=status['scenario']['world']
        payload='reset: {all: true}' if reset else f'pause: {str(pause).lower()}'
        env=dict(os.environ,GZ_PARTITION='dronecontrol')
        result=subprocess.run(['gz','service','-s',f'/world/{world}/control','--reqtype','gz.msgs.WorldControl',
            '--reptype','gz.msgs.Boolean','--timeout','2000','--req',payload],env=env,capture_output=True,text=True,timeout=3)
        if result.returncode or 'true' not in result.stdout:
            raise RuntimeError('Gazebo world control failed: '+result.stderr[-400:])
        return dict(state=event)

    def pause(self):
        return self._control(pause=True)

    def resume(self):
        return self._control()

    def reset(self):
        status=self.status()
        if not status['running'] or status['scenario']['sitl_only']:
            raise Conflict('A running Gazebo world is required')
        scenario=dict(status['scenario'])
        # Harmonic's in-place reset can leave contact publishers unavailable.
        # Recreate every owned sensor/physics/FC process for a coherent epoch.
        self.stop()
        result=self.start(**scenario)
        return dict(result,state='reset',reason='Fresh SIM generation; wait for telemetry and sensors before new control')
