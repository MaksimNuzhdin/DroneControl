"""Latest-only Gazebo image ingress; no synthetic fallback or world pose access."""
from __future__ import annotations
import collections
import importlib
import threading
import time
import uuid
import cv2
import numpy as np


class GazeboFrames:
    kind = 'gazebo'
    name = 'Gazebo onboard camera'

    def __init__(self, camera_id='front'):
        cv2.setNumThreads(1)
        self.lock = threading.Lock()
        self.condition = threading.Condition(self.lock)
        self.camera_id = camera_id
        self.session = uuid.uuid4().hex
        self.frame_id = 0
        self.last_sim_time = None
        self.geometry_valid = True
        self.metadata = {}
        self.latest = None
        self.node = None
        self.error = 'Gazebo transport has not been initialized'
        self.subscriptions = []
        self.frozen = False
        self.times = collections.deque(maxlen=120)
        self.received = 0
        self.consumed = 0
        self.last_receive = None
        self.reset_callback = lambda reason: None

    def start(self):
        try:
            transport = importlib.import_module('gz.transport13')
            image_pb = importlib.import_module('gz.msgs10.image_pb2')
            self.node = transport.Node()
            for camera_id in ('front','down'):
                topic = '/dronecontrol/camera/'+camera_id
                callback = lambda msg, identity=camera_id: self._receive(msg, identity)
                if not self.node.subscribe(image_pb.Image, topic, callback):
                    raise RuntimeError('Could not subscribe to '+topic)
                self.subscriptions.append(topic)
            self.error = None
        except (ImportError, RuntimeError) as exc:
            self.error = 'Gazebo image ingress unavailable: '+str(exc)

    def _receive(self, msg, camera_id):
        if camera_id != self.camera_id or self.frozen:
            return
        # Gazebo PixelFormatType: RGB_INT8=3, BGR_INT8=8, L_INT8=1.
        channels = {3:3,8:3,1:1}.get(msg.pixel_format_type)
        if not channels or msg.width <= 0 or msg.height <= 0 or msg.width > 1920 or msg.height > 1080:
            self.error = 'Unsupported Gazebo pixel format or image dimensions'
            return
        packed = msg.width*channels
        step = msg.step or packed
        if step < packed or len(msg.data) != step*msg.height:
            self.error = 'Malformed Gazebo image stride'
            return
        image = np.frombuffer(msg.data,np.uint8).reshape(msg.height,step)[:,:packed].reshape(msg.height,msg.width,channels)
        if msg.pixel_format_type == 3:
            image = cv2.cvtColor(image,cv2.COLOR_RGB2BGR)
        elif channels == 1:
            image = cv2.cvtColor(image,cv2.COLOR_GRAY2BGR)
        sim_time = msg.header.stamp.sec+msg.header.stamp.nsec/1e9
        self.publish(image, sim_time)

    def publish(self, image, simulation_time):
        now = time.monotonic()
        if self.last_sim_time is not None and simulation_time == self.last_sim_time:
            return
        reset = self.last_sim_time is not None and simulation_time < self.last_sim_time
        if reset:
            self.reset('Simulation clock rewound')
        with self.lock:
            self.last_sim_time = simulation_time
            self.frame_id += 1
            self.received += 1
            self.last_receive = now
            self.times.append(now)
            self.latest = (image.copy(), dict(frame_id=self.frame_id,source_epoch=self.session,
                camera_id=self.camera_id,capture_time=simulation_time,receive_time=now,
                clock_domain='simulation',receive_clock_domain='process_monotonic',
                geometry_valid=self.geometry_valid,end_to_end_latency_ms=None))
            self.error = None
            self.condition.notify_all()

    def read(self):
        with self.lock:
            if self.latest is None:
                return None
            frame,self.metadata = self.latest
            self.latest = None
            self.consumed += 1
            return frame

    def reset(self, reason):
        with self.lock:
            self.session = uuid.uuid4().hex
            self.latest = None
            self.metadata = {}
            self.frame_id = 0
            self.last_sim_time = None
            self.last_receive = None
            self.times.clear()
        self.reset_callback(reason)

    def switch_camera(self, camera_id):
        if camera_id not in ('front','down'):
            raise ValueError('Choose front or down')
        self.camera_id = camera_id
        self.reset('Active camera changed')

    def invalidate_geometry(self):
        self.geometry_valid = False
        self.reset('Camera image geometry changed; calibration invalidated')

    def status(self):
        with self.lock:
            age=time.monotonic()-self.last_receive if self.last_receive else None
            return dict(available=self.node is not None, error=self.error,camera_id=self.camera_id,
                        source_epoch=self.session,frame_id=self.frame_id,queue_size=int(self.latest is not None),
                        received=self.received,consumed=self.consumed,dropped=max(0,self.received-self.consumed-int(self.latest is not None)),
                        source_fps=round((len(self.times)-1)/(self.times[-1]-self.times[0]),2) if age is not None and age<=.5 and len(self.times)>1 and self.times[-1]>self.times[0] else 0,
                        frame_age_ms=age*1000 if age is not None else None,
                        geometry_valid=self.geometry_valid,latency_ms=None,
                        latency_reason='Simulation capture clock and process receive clock are not synchronized')

    def close(self):
        if self.node:
            for topic in self.subscriptions:
                self.node.unsubscribe(topic)
        self.node = None
