import unittest
from dronecontrol.authority import Authority
from dronecontrol.domain import Conflict


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        self.now=10
        self.control=Authority(clock=lambda:self.now)
        self.lease=self.control.acquire('first','KEYBOARD')

    def packet(self,sequence=0):
        return dict(token=self.lease['token'],generation=self.lease['generation'],sequence=sequence)

    def test_second_client_cannot_acquire(self):
        with self.assertRaises(Conflict):self.control.acquire('second','KEYBOARD')

    def test_deadline_cannot_be_revived_by_late_renewal(self):
        self.now+=.301
        with self.assertRaises(Conflict):self.control.validate(self.packet())
        self.assertIsNone(self.control.lease)

    def test_sequence_replay_and_out_of_order_are_rejected(self):
        self.control.validate(self.packet(4))
        for seq in (4,2):
            with self.assertRaises(Conflict):self.control.validate(self.packet(seq))
        self.control.validate(self.packet(5))

    def test_generation_invalidates_old_authority(self):
        self.control.revoke('reset')
        self.control.acquire('first','KEYBOARD')
        with self.assertRaises(Conflict):self.control.validate(self.packet())

    def test_watchdog_zeros_velocity_and_removes_owner(self):
        self.control.velocity=(2,1,0,0)
        self.now+=1
        self.assertTrue(self.control.tick())
        self.assertEqual(self.control.velocity,(0,0,0,0))
        self.assertEqual(self.control.public()['source'],'NONE')

    def test_lease_token_is_not_in_public_snapshot(self):
        self.assertNotIn('token',self.control.public())

    def test_invalid_sequences_cannot_refresh_lease(self):
        expiry=self.control.lease['expires_at']
        for seq in (True,1.2,-1,float('nan')):
            with self.assertRaises(ValueError):self.control.validate(self.packet(seq))
        self.assertEqual(self.control.lease['expires_at'],expiry)
