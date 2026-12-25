import unittest
from okx import news_match
class News(unittest.TestCase):
 def test_headline(self): self.assertFalse(news_match('It’s time to update the store-of-value definition in the age of AI and hacking',['hack']))
 def test_generic(self): self.assertFalse(news_match('What is a crypto exploit?',['exploit']))
 def test_hack(self): self.assertTrue(news_match('Exchange hacked overnight',['hack']))
 def test_loss(self): self.assertTrue(news_match('Protocol loses $4M in exploit',['exploit']))
 def test_delist(self): self.assertTrue(news_match('Exchange delists token',['delist']))
 def test_custom(self): self.assertTrue(news_match('Trading suspension announced',['trading suspension']))
