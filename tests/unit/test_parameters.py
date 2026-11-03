import unittest
from dronecontrol.parameters import ParameterReadback
from test_link import Sender

class ParameterTests(unittest.TestCase):
    def setUp(self):
        self.reader=ParameterReadback();self.sender=Sender()
        self.reader.start({'PLND_ENABLED':1,'PLND_TYPE':1},100)

    def test_complete_matching_readback_required(self):
        self.reader.receive('UNRELATED',1)
        self.reader.receive('PLND_ENABLED',1)
        self.assertEqual(self.reader.state,'reading')
        self.reader.tick(100,self.sender,(1,1))
        self.assertEqual(self.sender.sent,[('param_request_read_send',(1,1,b'PLND_TYPE',-1))])
        self.reader.receive('PLND_TYPE',1)
        self.assertEqual(self.reader.state,'verified')
        self.reader.reset();self.assertEqual(self.reader.state,'unverified')

    def test_wrong_backend_and_nonfinite_fail_closed(self):
        for value in (3,float('nan'),float('inf')):
            self.reader.start({'PLND_TYPE':1},100)
            self.reader.receive('PLND_TYPE',value)
            self.assertEqual(self.reader.state,'failed')

    def test_missing_parameter_has_bounded_retries(self):
        for i in range(5):self.reader.tick(100+i,self.sender,(1,1))
        self.assertEqual(self.reader.state,'failed')
        self.assertEqual(len(self.sender.sent),8)
