"""Real pymavlink parser and serial transport over a local pseudoterminal."""
import json
import os
import time
import unittest
from dronecontrol.autopilot import AutopilotLink,M
from dronecontrol.domain import ROOT


class SerialTests(unittest.TestCase):
    def test_heartbeat_and_ack_over_pseudoterminal(self):
        master,slave=os.openpty()
        profile=json.loads((ROOT/'configs/hardware.template.json').read_text());profile['endpoint']=os.ttyname(slave)
        link=AutopilotLink(lambda *a,**kw:None)
        try:
            link.connect(profile)
            sender=M.MAVLink(None,srcSystem=1,srcComponent=1)
            heartbeat=M.MAVLink_heartbeat_message(2,3,1,4,4,3)
            os.write(master,heartbeat.pack(sender))
            deadline=time.monotonic()+1
            while not link.ready() and time.monotonic()<deadline:link.poll()
            self.assertTrue(link.ready())
            command=link.command('arm')
            os.write(master,M.MAVLink_command_ack_message(M.MAV_CMD_COMPONENT_ARM_DISARM,M.MAV_RESULT_DENIED).pack(sender))
            deadline=time.monotonic()+1
            while link.commands[command['command_id']]['state']=='pending' and time.monotonic()<deadline:link.poll()
            self.assertEqual(link.commands[command['command_id']]['state'],'rejected')
        finally:
            link.close();os.close(master);os.close(slave)
