import os, platform, sys, tempfile, unittest
from unittest.mock import patch
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from cpu_budget_guard import evaluate_budget
import hardware_advisor
class BudgetTests(unittest.TestCase):
 def setUp(self):
  self.cpu={'model':'Test CPU','isa':{'sse2':True,'sse4.2':True}}
  self.cfg={'capture_rate':44100,'dsp_block_frames':1024,'oversampling':16,'output_mode':'pcm'}
 def test_unmeasured_is_not_eligible(self):
  r=evaluate_budget(self.cfg,self.cpu,None); self.assertFalse(r['eligible']); self.assertFalse(r['start_allowed']); self.assertFalse(r['qualified']); self.assertEqual(r['state'],'unmeasured')
 def test_matching_benchmark_passes_only_with_margin(self):
  sig=f'{platform.machine().lower()}|Test CPU|sse2,sse4.2'
  b={'p99_block_ms':2.0,'cpu_signature':sig,'sample_rate':44100,'block_frames':1024,'oversampling':16,'output_mode':'pcm','runs':10000,'xruns':0}
  result=evaluate_budget(self.cfg,self.cpu,b); self.assertTrue(result['eligible']); self.assertTrue(result['start_allowed']); self.assertTrue(result['qualified'])
 def test_matching_but_over_budget_benchmark_cannot_start(self):
  sig=f'{platform.machine().lower()}|Test CPU|sse2,sse4.2'
  b={'p99_block_ms':20.0,'cpu_signature':sig,'sample_rate':44100,'block_frames':1024,'oversampling':16,'output_mode':'pcm','runs':10000,'xruns':0}
  result=evaluate_budget(self.cfg,self.cpu,b)
  self.assertEqual(result['state'],'over-budget')
  self.assertFalse(result['eligible'])
  self.assertFalse(result['start_allowed'])
  self.assertFalse(result['qualified'])
 def test_microbenchmark_is_observational_not_qualification(self):
  b={'benchmark_kind':'dsp_microbench','p99_block_ms':2.0,'cpu_signature':f'{platform.machine().lower()}|Test CPU|sse2,sse4.2','sample_rate':44100,'block_frames':1024,'oversampling':16,'output_mode':'pcm','runs':10000}
  r=evaluate_budget(self.cfg,self.cpu,b); self.assertFalse(r['eligible']); self.assertFalse(r['start_allowed']); self.assertFalse(r['qualified']); self.assertEqual(r['state'],'measured-observation')
 def test_xrun_fails(self):
  b={'p99_block_ms':2.0,'cpu_signature':f'{platform.machine().lower()}|Test CPU|sse2,sse4.2','sample_rate':44100,'block_frames':1024,'oversampling':16,'output_mode':'pcm','runs':10000,'xruns':1}
  result=evaluate_budget(self.cfg,self.cpu,b); self.assertFalse(result['eligible']); self.assertFalse(result.get('start_allowed',False))

 def test_safety_interlock_blocks_unqualified_cpu_budget(self):
  advice={'cpu_budget':{'eligible':False,'start_allowed':False,'qualified':False,'reason':'benchmark assente'},'checks':[],'overall':'needs-verification'}
  with patch.object(hardware_advisor,'advise',return_value=advice), patch.object(hardware_advisor.platform,'system',return_value='Windows'):
   report=hardware_advisor.safety_report({})
  self.assertFalse(report['can_start'])
  self.assertTrue(any('CPU non qualificata' in item for item in report['blockers']))

 def test_safety_interlock_accepts_only_qualified_cpu_budget(self):
  advice={'cpu_budget':{'eligible':True,'start_allowed':True,'qualified':True,'reason':None},'checks':[],'overall':'compatible'}
  with patch.object(hardware_advisor,'advise',return_value=advice), patch.object(hardware_advisor.platform,'system',return_value='Windows'):
   report=hardware_advisor.safety_report({})
  self.assertFalse(any('CPU non qualificata' in item for item in report['blockers']))

if __name__=='__main__': unittest.main()
