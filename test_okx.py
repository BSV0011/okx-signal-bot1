import unittest
from okx import *
class OKX(unittest.TestCase):
 def test_gap(self):
    e=Engine(None,':memory:');insert_coverage(e.d,897,905);insert_coverage(e.d,905,1000);insert_coverage(e.d,1005,1010);self.assertEqual(dict(e.d.execute('select * from cover')),{0:3,900:10})
 def test_restart(self):
    import tempfile,os
    with tempfile.TemporaryDirectory() as d:
      p=os.path.join(d,'db');e=Engine(None,p)
      with e.d:insert_coverage(e.d,900,921)
      e.d.close();e=Engine(None,p);self.assertEqual(e.d.execute('select n from cover').fetchone()[0],21);e.d.close()
 def test_history(self):
    z=100*Q;c={i:900 for i in range(z-96*Q,z+1,Q)};del c[z-Q];del c[z-2*Q];self.assertTrue(eligible(c,z));self.assertEqual(len(hist_for({},c,z)),94);c[z]=700;self.assertFalse(eligible(c,z))
 def test_fresh(self):
    v=dict(side=1,at=900,until=1800,lo=100,hi=102,sl=98,tp1=106);self.assertTrue(fresh(v,[900000,0,103,99,101],1600));self.assertFalse(fresh(v,[900000,0,106,99,101],1600))
