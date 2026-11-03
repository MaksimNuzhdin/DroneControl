"""Own only recorded child process groups; never kill unrelated processes."""
from __future__ import annotations
import json
import os
import signal
import socket
import subprocess
import time
from pathlib import Path
from .domain import Conflict


def check_port(port, udp=False):
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM if udp else socket.SOCK_STREAM) as sock:
        try:
            if not udp:
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            sock.bind(('127.0.0.1',port))
        except OSError:
            raise Conflict(f'Port {port} is already occupied')


def identity(pid):
    try:
        parts=Path(f'/proc/{pid}/stat').read_text().split(') ',1)[1].split()
        return None if parts[0]=='Z' else parts[19]
    except (FileNotFoundError,ProcessLookupError,IndexError):
        return None


class ProcessGroup:
    def __init__(self, directory):
        self.directory=Path(directory)
        self.directory.mkdir(parents=True,exist_ok=True)
        self.state_path=self.directory/'processes.json'

    def records(self):
        try:
            return json.loads(self.state_path.read_text())
        except FileNotFoundError:
            return []

    def _save(self, records):
        path=self.state_path.with_suffix('.tmp')
        path.write_text(json.dumps(records,indent=2))
        path.replace(self.state_path)

    def status(self):
        return [dict(row,alive=identity(row['pid']) == row['identity']) for row in self.records()]

    def start(self, name, argv, cwd, env=None):
        records=self.records()
        if any(row['name']==name and identity(row['pid'])==row['identity'] for row in records):
            raise Conflict(f'Owned process {name} is already running')
        logfile=self.directory/(name+'.log')
        with logfile.open('ab') as output:
            process=subprocess.Popen(argv,cwd=cwd,env=env,stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
        row=dict(name=name,pid=process.pid,identity=identity(process.pid),argv=argv,log=str(logfile),started_at=time.time())
        records=[r for r in records if r['name']!=name]+[row]
        self._save(records)
        # Reap early failures; the caller performs protocol-specific readiness checks.
        time.sleep(.1)
        if process.poll() is not None:
            raise RuntimeError(f'{name} exited with {process.returncode}; inspect {logfile}')
        return row

    def stop(self, names=None):
        records=self.records()
        for row in reversed(records):
            if names and row['name'] not in names:
                continue
            pid=row['pid']
            if identity(pid)!=row['identity']:
                continue
            os.killpg(pid,signal.SIGTERM)
            deadline=time.monotonic()+10
            while identity(pid)==row['identity'] and time.monotonic()<deadline:
                try:
                    os.waitpid(pid,os.WNOHANG)
                except ChildProcessError:
                    pass
                time.sleep(.05)
            if identity(pid)==row['identity']:
                os.killpg(pid,signal.SIGKILL)
        self._save([r for r in records if names and r['name'] not in names])
        return dict(stopped=True)
