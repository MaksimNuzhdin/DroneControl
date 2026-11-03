"""Bounded asynchronous MAVLink parameter readback; never writes FC parameters."""
import math


class ParameterReadback:
    def __init__(self):
        self.reset()

    def reset(self):
        self.state='unverified';self.expected={};self.observed={};self.attempts=0;self.retry_at=0;self.reason='Explicit SIM commissioning required'

    def start(self,expected,now):
        self.reset();self.state='reading';self.expected=dict(expected);self.retry_at=now
        self.reason='Reading the selected flight controller parameters'

    def receive(self,name,value):
        if self.state!='reading' or name not in self.expected:
            return
        if not math.isfinite(value) or not math.isclose(value,self.expected[name],abs_tol=1e-4,rel_tol=1e-5):
            self.state='failed';self.reason=f'{name}: expected {self.expected[name]}, observed {value}'
            return
        self.observed[name]=value
        if self.observed.keys()==self.expected.keys():
            self.state='verified';self.reason='Every required SIM parameter matched FC readback'

    def tick(self,now,sender,target):
        if self.state!='reading' or now<self.retry_at:
            return
        if self.attempts>=4:
            self.state='failed';self.reason='Parameter readback timeout; explicit retry required'
            return
        for name in self.expected.keys()-self.observed.keys():
            sender.param_request_read_send(*target,name.encode('ascii'),-1)
        self.attempts+=1;self.retry_at=now+1

    def public(self):
        return dict(state=self.state,reason=self.reason,expected=dict(self.expected),observed=dict(self.observed),attempts=self.attempts)
