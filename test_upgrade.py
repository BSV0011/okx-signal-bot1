import unittest,json,asyncio,time
from unittest.mock import AsyncMock
from types import SimpleNamespace
from journal import database,outcome,report
from marketview import chart,score,caption
from service import Service
class Upgrade(unittest.IsolatedAsyncioTestCase):
 def setUp(self):
    self.v=dict(s='TEST-USDT-SWAP',side=1,sl=98,tp1=104,lo=99,hi=101,entry=100,stamp=120002,until=120900,ratio=4,oi=-.01)
    self.s=Service.__new__(Service);self.s.db=database(':memory:');self.s.e=SimpleNamespace(api=AsyncMock());self.s.db.execute('INSERT INTO signals(id,data,cursor,created) VALUES(1,?,120000,?)',(json.dumps(self.v),time.time()))
 async def test_first_bar(self):
    self.s.e.api.return_value=[['120000000','100','105','99','104',0,0,0,'1']];await self.s.settle(self.s.db.execute('SELECT * FROM signals').fetchone());self.assertEqual(self.s.db.execute('SELECT state FROM signals').fetchone()[0],'unknown')
 async def test_second_bar(self):
    self.s.e.api.return_value=[[str(t*1000),'100',h,'99','100',0,0,0,'1'] for t,h in [(120000,'101'),(120060,'105')]];await self.s.settle(self.s.db.execute('SELECT * FROM signals').fetchone());self.assertIn('100.0%',report(self.s.db,7,time.time()))
 def test_short(self):
    v=dict(self.v,side=-1,tp1=96,sl=102);self.assertEqual(outcome(v,95,101),'tp');self.assertEqual(outcome(v,96,102),'unknown');self.assertEqual(outcome(v,97,103),'sl')
 def test_chart(self):
    self.assertTrue(chart(self.v,[[120000,'100','103','99','101']]).startswith(b'\x89PNG'));self.assertLessEqual(score(self.v),10);self.assertNotIn('OKX',caption(self.v,'open',None))
