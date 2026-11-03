"""Evaluator-only truth access. Never imported by dronecontrol flight/vision."""
import threading
import time
from gz.transport13 import Node
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.msgs10.contacts_pb2 import Contacts

class GazeboObserver:
    def __init__(self,world):
        self.node=Node();self.lock=threading.Lock();self.poses={}
        self.last_contact=None;self.unexpected_contacts=[]
        names=['ground','road','launch_pad']+[f'{prefix}_{i}' for prefix in ('building','parked_car','obstacle') for i in range(4)]
        self.contact_topics=[f'/world/{world}/model/{name}/link/link/sensor/contact/contact' for name in names]
        for topic in self.contact_topics:
            self.node.subscribe(Contacts,topic,self._contacts)
        self.topic=f'/world/{world}/pose/info'
        if not self.node.subscribe(Pose_V,self.topic,self._poses):
            raise RuntimeError('Could not subscribe to evaluator pose truth')

    def _poses(self,msg):
        with self.lock:
            for pose in msg.pose:
                if pose.name in ('drone','follow_target'):
                    self.poses[pose.name]=dict(position=[pose.position.x,pose.position.y,pose.position.z],
                        quaternion=[pose.orientation.w,pose.orientation.x,pose.orientation.y,pose.orientation.z],
                        simulation_time=msg.header.stamp.sec+msg.header.stamp.nsec/1e9,received_at=time.monotonic())

    def snapshot(self):
        with self.lock:
            return {name:dict(value) for name,value in self.poses.items()}

    def _contacts(self,msg):
        for contact in msg.contact:
            names=[contact.collision1.name,contact.collision2.name]
            if any('drone::' in name for name in names):
                event=dict(collisions=names,received_at=time.monotonic())
                with self.lock:
                    self.last_contact=event
                    if any(any(prefix in name for prefix in ('building_','parked_car_','obstacle_')) for name in names):
                        if len(self.unexpected_contacts)<64:self.unexpected_contacts.append(event)

    def contacts(self):
        with self.lock:
            return dict(last_contact=self.last_contact,unexpected=list(self.unexpected_contacts))

    def close(self):
        self.node.unsubscribe(self.topic)
        for topic in self.contact_topics:self.node.unsubscribe(topic)
        self.node=None
