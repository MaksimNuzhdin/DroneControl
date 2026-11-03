"""Process-lifetime exclusion for explicit project flight tests."""
import fcntl
from dronecontrol.domain import ROOT

_lock=None

def claim():
    global _lock
    directory=ROOT/'runtime';directory.mkdir(exist_ok=True)
    _lock=(directory/'flight-check.lock').open('a')
    try:
        fcntl.flock(_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('Another explicit SIM flight check is active. Wait for its observed landing and completion.')
