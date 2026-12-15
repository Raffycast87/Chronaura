import importlib.util, pathlib, unittest
p=pathlib.Path(__file__).parents[1]/'tools'/'plan_fir_cascade.py'
spec=importlib.util.spec_from_file_location('planner',p); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
class CascadePlannerTests(unittest.TestCase):
 def test_2x_2x_4x(self):
  r=m.plan(16,[2,2,4],44100)
  self.assertEqual(r['output_rate'],705600); self.assertFalse(r['runtime_eligible']); self.assertEqual(len(r['stages']),3)
 def test_reject_wrong_product(self):
  with self.assertRaises(ValueError): m.plan(16,[2,4],44100)
if __name__=='__main__': unittest.main()
