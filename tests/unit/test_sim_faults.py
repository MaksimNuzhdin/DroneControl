import unittest
from dronecontrol.sim_faults import SimulationFaults
from dronecontrol.domain import Conflict
from test_link import Sender

class SimulationFaultTests(unittest.TestCase):
    def setUp(self):self.faults=SimulationFaults();self.sender=Sender()

    def test_read_before_write_and_explicit_readback_then_restore_original(self):
        f=self.faults;f.start('low_battery',True,0);f.tick(0,self.sender,(1,1))
        self.assertEqual(self.sender.sent[0][0],'param_request_read_send')
        f.receive('SIM_BATT_VOLTAGE',12.2,9,0)
        f.tick(0,self.sender,(1,1));self.assertEqual(self.sender.sent[-1][0],'param_set_send')
        f.receive('SIM_BATT_VOLTAGE',9.5,9,0);self.assertNotIn('low_battery',f.active)
        f.tick(.2,self.sender,(1,1));f.receive('SIM_BATT_VOLTAGE',9.5,9,.2)
        self.assertTrue(f.active['low_battery'])
        f.start('low_battery',False,1);f.tick(1,self.sender,(1,1))
        self.assertEqual(self.sender.sent[-1][1][3],12.2)
        f.tick(1.2,self.sender,(1,1));f.receive('SIM_BATT_VOLTAGE',12.2,9,1.2)
        self.assertFalse(f.active['low_battery'])

    def test_unknown_fault_restore_without_original_and_timeout_fail_closed(self):
        with self.assertRaises(ValueError):self.faults.start('arbitrary',True,0)
        with self.assertRaises(Conflict):self.faults.start('gps_loss',False,0)
        self.faults.start('gps_loss',True,0)
        for now in range(5):self.faults.tick(now,self.sender,(1,1))
        self.assertEqual(self.faults.status()['exchange']['state'],'failed')
        self.assertFalse(self.faults.active)

    def test_disconnect_cancels_pending_write(self):
        self.faults.start('gps_loss',True,0)
        self.faults.cancel_exchange();self.faults.tick(100,self.sender,(1,1))
        self.assertFalse(self.sender.sent)
