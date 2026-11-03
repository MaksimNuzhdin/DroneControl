"""SIM-only receiver adapter on a separate MAVLink output. No GCS heartbeat."""
import threading
import time
from pymavlink import mavutil
from .domain import Conflict, fields, integer


class VirtualRC:
    def __init__(self):
        self.connection=None
        self.lock=threading.RLock()
        self.active=True
        self.expires=0
        self.channels=None
        self.observed_mode=None
        self.observed_armed=None
        self.last_heartbeat=None
        self.thread=threading.Thread(target=self._loop,daemon=True,name='virtual-rc-receiver')
        self.thread.start()

    def submit(self, values):
        fields(values,('roll','pitch','throttle','yaw','mode_pwm','enabled'))
        if not isinstance(values['enabled'],bool):
            raise ValueError('enabled must be boolean')
        channels=[integer(values[key],key,1000,2000) for key in ('roll','pitch','throttle','yaw','mode_pwm')]
        with self.lock:
            if self.connection is None:
                self.connection=mavutil.mavlink_connection('udpin:127.0.0.1:14551',source_system=255,source_component=192)
            self.channels=channels if values['enabled'] else None
            self.expires=time.monotonic()+.3
            if not values['enabled']:
                self.connection.mav.rc_channels_override_send(1,1,*([0]*8))
        return self.status()

    def status(self):
        with self.lock:
            return dict(active=self.channels is not None,observed_mode=self.observed_mode,observed_armed=self.observed_armed,
                        heartbeat_age_ms=(time.monotonic()-self.last_heartbeat)*1000 if self.last_heartbeat else None,
                        ttl_ms=300,hardware_test='NOT RUN',heartbeat_transmission=False)

    def _loop(self):
        while self.active:
            with self.lock:
                if self.connection:
                    for _ in range(100):
                        msg=self.connection.recv_match(blocking=False)
                        if msg is None:break
                        if msg.get_type()=='HEARTBEAT' and msg.get_srcSystem()==1 and msg.get_srcComponent()==1:
                            self.observed_mode=mavutil.mode_string_v10(msg)
                            self.observed_armed=bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
                            self.last_heartbeat=time.monotonic()
                    if self.channels:
                        if time.monotonic()>=self.expires:
                            self.connection.mav.rc_channels_override_send(1,1,*([0]*8))
                            self.channels=None
                        else:
                            self.connection.mav.rc_channels_override_send(1,1,*self.channels,65535,65535,65535)
            time.sleep(.05)

    def close(self):
        self.active=False;self.thread.join(timeout=1)
        with self.lock:
            if self.connection:
                self.connection.mav.rc_channels_override_send(1,1,*([0]*8))
                self.connection.close()
