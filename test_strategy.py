import unittest
from strategy import *
class Strategy(unittest.TestCase):
 def setUp(self):self.b=[(i*Q,105,107,103,105) for i in range(18)]
 def go(self,bar,oi=-.02):return detect(self.b+[bar],100,110,oi,(400,400),[(100,100)]*96)
 def test_long(self):
    s=self.go((18*Q,101,102,98,101));status,p=retest(s,(19*Q,101,102,100,100.5),100.5,'.01');self.assertEqual(status,'active');self.assertLess(p['sl'],98);self.assertGreaterEqual(p['tp2']-p['hi']+.00001,2*(p['hi']-p['sl']))
 def test_short(self):
    s=self.go((18*Q,109,112,108,109));status,p=retest(s,(19*Q,109,110,108,109.5),109.5,'.01');self.assertEqual(status,'active');self.assertGreater(p['sl'],112);self.assertLess(p['tp2'],p['tp1'])
 def test_no_oi(self):self.assertIsNone(self.go((18*Q,101,102,98,101),0))
 def test_no_chase(self):
    s=self.go((18*Q,101,102,98,101));self.assertEqual(retest(s,(19*Q,101,104,100,103),103,'.01')[0],'wait')
 def test_lost_level(self):
    s=self.go((18*Q,101,102,98,101));self.assertEqual(retest(s,(19*Q,101,102,99,99),99,'.01')[0],'cancel')
