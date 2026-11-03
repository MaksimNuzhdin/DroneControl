"""Whitelisted SIM-only sensor parameter faults with original-value restoration."""
import math
from .domain import Conflict

FAULTS={'gps_loss':('SIM_GPS_DISABLE',1.),'gps_glitch':('SIM_GPS_GLITCH_X',100.),'low_battery':('SIM_BATT_VOLTAGE',9.5)}

class SimulationFaults:
    def __init__(self):self.reset()

    def reset(self):
        self.saved={};self.active={};self.pending=None;self.last=None

    def cancel_exchange(self):
        if self.pending:
            self.pending.update(state='failed',reason='Transport changed; no fault write will resume automatically')
            self.last=self.pending;self.pending=None

    def start(self,kind,enabled,now):
        if kind not in FAULTS or not isinstance(enabled,bool):raise ValueError('Choose a supported SIM sensor fault and boolean enabled')
        if self.pending:raise Conflict('A SIM parameter fault exchange is already active')
        if not enabled and kind not in self.saved:raise Conflict('No original parameter value is retained; restart the isolated SIM to restore defaults')
        name,value=FAULTS[kind]
        self.pending=dict(kind=kind,enabled=enabled,name=name,value=value if enabled else self.saved[kind]['value'],
            state='reading' if enabled and kind not in self.saved else 'writing',attempts=0,retry_at=now,read_sent=False,
            reason='Awaiting original parameter readback' if enabled else 'Restoring observed original parameter value')
        self.last=self.pending
        return self.status()

    def receive(self,name,value,param_type,now):
        p=self.pending
        if not p or name!=p['name'] or not math.isfinite(value):return
        if p['state']=='reading':
            self.saved[p['kind']]=dict(value=value,param_type=param_type)
            p.update(state='writing',attempts=0,retry_at=now,reason='Original value retained; awaiting write/readback')
        elif p['state']=='verifying' and p['read_sent'] and math.isclose(value,p['value'],rel_tol=1e-5,abs_tol=1e-4):
            self.active[p['kind']]=p['enabled'];p.update(state='verified',reason='SIM parameter confirmed by explicit readback')
            self.last=dict(p);self.pending=None

    def tick(self,now,sender,target):
        p=self.pending
        if not p or now<p['retry_at']:return
        if p['attempts']>=4:
            p.update(state='failed',reason='SIM parameter exchange timed out; inspect state and explicitly restore or restart SIM')
            self.last=dict(p);self.pending=None;return
        p['attempts']+=1;p['retry_at']=now+1
        if p['state']=='writing':
            sender.param_set_send(*target,p['name'].encode(),p['value'],self.saved[p['kind']]['param_type'])
            p.update(state='verifying',attempts=0,retry_at=now+.1,read_sent=False)
        else:
            sender.param_request_read_send(*target,p['name'].encode(),-1)
            if p['state']=='verifying':p['read_sent']=True

    def status(self):
        exchange={k:v for k,v in (self.pending or self.last or {}).items() if k not in ('retry_at','read_sent')}
        return dict(active=dict(self.active),exchange=exchange or None)
