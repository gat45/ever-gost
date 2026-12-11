import unittest
import tempfile
from pathlib import Path
import agent, ever_gost, feedback

class Tests(unittest.TestCase):
    def test_analysis(self):
        result=agent.analyze([{"role":"assistant","content":"Hypothesis"},{"role":"user","content":"Vérifie et creuse"}])
        self.assertEqual({x["rule"] for x in result},{"verify_evidence","deepen_research"})
        self.assertTrue(all(x["status"]=="unconfirmed" for x in result))
    def test_assistant_not_user(self):
        self.assertEqual(agent.analyze([{"role":"assistant","content":"go code"}]),[])
    def test_memory_and_policy(self):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/"db")
            db=ever_gost.connect(path)
            f=feedback.connect(path)
            with db:
                db.execute("INSERT INTO memory(context,decision,source) VALUES(?,?,?)",("benchmark phone","measure","synthetic"))
            self.assertEqual(len(ever_gost.recall(db,"phone")),1)
            for i in range(3):
                feedback.learn(f,"verify","benchmark","measure",True,str(i))
            self.assertIn("verify",feedback.policy(f))
            for i in range(4):
                feedback.learn(f,"verify","benchmark","changed",False,str(i+3))
            self.assertNotIn("verify",feedback.policy(f))
            self.assertEqual(len(agent.prompt(db,"phone")),2)
            f.close(); db.close()
    def test_invalid_port(self):
        with self.assertRaises(ValueError):
            agent.infer([],0)
if __name__=="__main__":
    unittest.main()
