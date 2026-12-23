import unittest
from extract import normalize
class T(unittest.TestCase):
    def test_missing_tip_total(self):
        d=normalize({"merchant":"X","total":None,"items":[{"name":"A","amount":1.005},{"name":"B"}]})
        self.assertIsNone(d["tip"]); self.assertIsNone(d["total"]); self.assertEqual(len(d["items"]),1)
    def test_round(self):
        self.assertEqual(normalize({"total":12.534})["total"],12.53)
if __name__=="__main__": unittest.main()
