"""One monotonic, sequenced control lease. All calls use the companion lock."""
import secrets
import time
from .domain import Conflict, integer, fields


class Authority:
    def __init__(self, ttl=.3, clock=time.monotonic):
        self.clock, self.ttl = clock, ttl
        self.generation = 0
        self.lease = None
        self.reason = 'No control owner'
        self.velocity = (0., 0., 0., 0.)
        self.last_intention = 0.

    def revoke(self, reason):
        self.generation += 1
        self.lease = None
        self.velocity = (0., 0., 0., 0.)
        self.reason = reason

    def tick(self):
        if self.lease and self.clock() >= self.lease['expires_at']:
            self.revoke('Control lease expired; explicit reacquisition required')
            return True
        return False

    def acquire(self, owner, source):
        self.tick()
        if self.lease:
            raise Conflict('Another control lease is active')
        if not isinstance(owner, str) or not 1 <= len(owner) <= 80 or source not in ('KEYBOARD', 'TASK'):
            raise ValueError('Expected an owner and KEYBOARD or TASK source')
        self.generation += 1
        self.lease = dict(token=secrets.token_urlsafe(24), owner=owner, source=source,
                          generation=self.generation, sequence=-1, expires_at=self.clock()+self.ttl)
        self.reason = 'Control granted explicitly'
        return dict(self.lease)

    def validate(self, values, renew=True):
        fields(values, ('token', 'generation', 'sequence'))
        integer(values['generation'], 'generation', 1, 2**53-1)
        integer(values['sequence'], 'sequence', 0, 2**53-1)
        self.tick()
        lease = self.lease
        if not lease or not isinstance(values['token'], str) or not secrets.compare_digest(values['token'], lease['token']) or values['generation'] != lease['generation']:
            raise Conflict('Expired or superseded control lease')
        if values['sequence'] <= lease['sequence']:
            raise Conflict('Duplicate or out-of-order command sequence')
        lease['sequence'] = values['sequence']
        if renew:
            lease['expires_at'] = self.clock()+self.ttl
        return lease

    def public(self):
        lease = self.lease
        return dict(source=lease['source'] if lease else 'NONE', generation=self.generation, reason=self.reason,
                    owner=lease['owner'] if lease else None,
                    expires_in_ms=max(0, round((lease['expires_at']-self.clock())*1000)) if lease else 0,
                    command_age_ms=round((self.clock()-self.last_intention)*1000) if self.last_intention else None)
