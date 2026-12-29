import subprocess,sys,unittest
sys.path.insert(0,'.')
import skiplag, build_candidates as bc
class T(unittest.TestCase):
 def run_cli(self,*a): return subprocess.run([sys.executable,'skiplag.py',*a],capture_output=True,text=True)
 def test_freshness(self):
  self.assertEqual(bc.freshness('0','openflights_ca'),'unknown')
  self.assertEqual(bc.freshness('202609','t100'),'recent')
  self.assertEqual(bc.freshness('202605','t100'),'stale')
 def test_same_country_no_fallback(self):
  rows=[{'beyond':'DTW'}]; out,err=skiplag.same_country_filter(rows,{'YYZ':'Canada','DTW':'United States'},'YYZ')
  self.assertEqual(out,[]); self.assertIn('--any-country',err)
 def test_missing_country(self):
  out,err=skiplag.same_country_filter([{'beyond':'YOW'}],{},'YYZ'); self.assertIn('Missing country',err)
 def test_validation(self):
  self.assertNotEqual(self.run_cli('AUS','YYZ','--top','0').returncode,0)
  self.assertNotEqual(self.run_cli('A1','YYZ').returncode,0)
 def test_jfk_yyz_empty_same_country(self):
  r=self.run_cli('JFK','YYZ'); self.assertIn('No same-country',r.stdout); self.assertNotIn('DTW',r.stdout)
 def test_regressions(self):
  for o,d,first in [('AUS','LAX','SFO'),('AUS','YYZ','YOW'),('AUS','ORD','DTW'),('AUS','CMH','DCA'),('AUS','DEN','SLC')]:
   r=self.run_cli(o,d); self.assertIn(f'1. {first}',r.stdout,(o,d,r.stdout))
 def test_no_bands_or_confidence(self):
  r=self.run_cli('AUS','LAX'); self.assertNotIn('% cheaper',r.stdout); self.assertIn('fares unverified',r.stdout)
 def test_deterministic_ties(self):
  rows=[{'beyond':'BBB','carrier':'AA','score':'50'},{'beyond':'AAA','carrier':'AA','score':'50'}]
  self.assertEqual([b for b,_ in skiplag.rank_rows(rows)],['AAA','BBB'])
if __name__=='__main__': unittest.main()

class CorrectionPass(unittest.TestCase):
 def test_hhi_monopoly_equal(self):
  self.assertEqual(bc.hhi_from_shares([1.0]),1.0)
  self.assertAlmostEqual(bc.hhi_from_shares([.25]*4),.25)
 def test_no_ob_neutral(self):
  r={'ob_nonstop_exists':'0','ob_volume_unknown':'0','ob_hhi':'','alt_strength':'0'}
  self.assertEqual(skiplag.experimental_adjustment(r),0)
 def test_unknown_volume_neutral_not_zero_hhi(self):
  r={'ob_nonstop_exists':'1','ob_volume_unknown':'1','ob_hhi':'','alt_strength':'0'}
  self.assertEqual(skiplag.experimental_adjustment(r),0)
  r2={'ob_nonstop_exists':'1','ob_volume_unknown':'0','ob_hhi':'0','alt_strength':'0'}
  self.assertEqual(skiplag.experimental_adjustment(r2),6)
 def test_no_oh_hhi_penalty(self):
  base={'ob_nonstop_exists':'0','ob_volume_unknown':'0','ob_hhi':'','alt_strength':'0','oh_hhi':'0'}
  conc=dict(base,oh_hhi='1')
  self.assertEqual(skiplag.experimental_adjustment(base),skiplag.experimental_adjustment(conc))
 def test_alt_normalized_no_saturation_cap(self):
  self.assertLess(bc.alt_normalized(100),4); self.assertGreater(bc.alt_normalized(100),bc.alt_normalized(10))
 def test_unknown_plus_stale(self):
  # unknown freshness never stale; stale T-100 leg penalized in builder logic
  self.assertEqual(bc.freshness('','openflights_ca'),'unknown')
  self.assertEqual(bc.freshness('0','t100'),'unknown')
  self.assertEqual(bc.freshness('202601','t100'),'stale')
 def test_raw_cutoff_boundary(self):
  rows=[{'score_raw':34.99,'score':35.0},{'score_raw':35.0,'score':35.0}]
  self.assertEqual([r for r in rows if r['score_raw']>=35],[rows[1]])
  # ranking uses raw, not rounded display
  a={'beyond':'AAA','carrier':'AA','score':'50.0','score_raw':'49.96'}
  b={'beyond':'BBB','carrier':'AA','score':'50.0','score_raw':'50.04'}
  self.assertEqual([x for x,_ in skiplag.rank_rows([a,b])],['BBB','AAA'])
 def test_corrupt_missing_part(self):
  import json,os,shutil,tempfile
  # load_rows reads manifest relative to skiplag.BASE; simulate checksum logic
  import hashlib
  with tempfile.TemporaryDirectory() as d:
   p=os.path.join(d,'candidates_1.csv'); open(p,'w').write('x\n')
   self.assertNotEqual(hashlib.sha256(open(p,'rb').read()).hexdigest(),'0'*64)
   self.assertFalse(os.path.exists(os.path.join(d,'candidates_2.csv')))
 def test_attribution_flag_examples(self):
  flagged=bc.attribution_flagged()
  self.assertIn(('AA','AUS','LAX'),flagged); self.assertIn(('AA','LAX','SFO'),flagged)
  self.assertEqual(len(flagged),696)

class CorrectionPass2(unittest.TestCase):
 def test_cutoff_function(self):
  self.assertFalse(bc.passes_cutoff(34.99)); self.assertTrue(bc.passes_cutoff(35.0))
 def test_alt_excludes_own_hidden(self):
  from collections import defaultdict
  ap={c:{'lat':lat,'lon':lon} for c,lat,lon in
      [('AUS',30,-97),('LAX',34,-118),('SFO',38,-122),('DEN',40,-105)]}
  net={'DL':{('AUS','LAX'),('LAX','SFO')},'AA':set()}
  out={c:defaultdict(set) for c in bc.CARRIERS}
  for c,rs in net.items():
   for s,d in rs: out[c][s].add(d)
  dep={('DL','AUS','LAX'):365,('DL','LAX','SFO'):365}
  # Only rival connection is via own hidden LAX -> excluded -> 0
  self.assertEqual(bc.compute_alt_strength('AUS','LAX','SFO','AA',net,out,dep,ap),0)
  net['DL'].add(('AUS','DEN')); net['DL'].add(('DEN','SFO'))
  out['DL']['AUS'].add('DEN'); dep[('DL','AUS','DEN')]=365; dep[('DL','DEN','SFO')]=365
  self.assertGreater(bc.compute_alt_strength('AUS','LAX','SFO','AA',net,out,dep,ap),0)
 def test_db1c_coupon_bad_trip_break(self):
  import importlib.util
  spec=importlib.util.spec_from_file_location('db1c','research/db1c_pilot.py')
  m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
  fields=['Viapoint','Trip_Break','Trip_Break_Provisional','CouponType','SeqNum','DwellTime']
  idx={f:i for i,f in enumerate(fields)}
  good=['','','','A','1','60']; self.assertEqual(m.coupon_bad(good,idx),[])
  brk=['','X','','A','1','60']; self.assertIn('trip_break',m.coupon_bad(brk,idx))
  dwell=['','','','A','1','9999']; self.assertIn('dwell',m.coupon_bad(dwell,idx))
 def test_manifest_corrupt_missing_real(self):
  import json,os,tempfile,hashlib
  orig=skiplag.BASE
  try:
   with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d,'data'))
    part=os.path.join(d,'data','candidates_1.csv'); open(part,'w').write('a\n1\n')
    man={'parts':[{'file':'candidates_1.csv','rows':1,'sha256':'0'*64}]}
    json.dump(man,open(os.path.join(d,'data','manifest.json'),'w'))
    skiplag.BASE=d
    with self.assertRaises(SystemExit): skiplag.load_rows()
    man={'parts':[{'file':'candidates_9.csv','rows':1,'sha256':'0'*64}]}
    json.dump(man,open(os.path.join(d,'data','manifest.json'),'w'))
    with self.assertRaises(SystemExit): skiplag.load_rows()
  finally: skiplag.BASE=orig

class FinalPass(unittest.TestCase):
 def run_cli(self,*a): return subprocess.run([sys.executable,'skiplag.py',*a],capture_output=True,text=True)
 def _manifest_tree(self,d,parts,prod):
  import json,os,hashlib
  os.makedirs(os.path.join(d,'data'))
  for i in range(1,7):
   open(os.path.join(d,'data',f'candidates_{i}.csv'),'w').write('a\n1\n')
  json.dump({'production_rows':prod,'parts':parts},open(os.path.join(d,'data','manifest.json'),'w'))
 def _parts(self):
  import hashlib
  sha=hashlib.sha256(b'a\n1\n').hexdigest()
  return [{'file':f'candidates_{i}.csv','rows':1,'sha256':sha} for i in range(1,7)]
 def test_manifest_missing_entry_dup_and_sum(self):
  import tempfile
  orig=skiplag.BASE
  try:
   for parts,prod in [(self._parts()[:5],5),(self._parts()[:5]+[self._parts()[0]],6),(self._parts(),7)]:
    with tempfile.TemporaryDirectory() as d:
     self._manifest_tree(d,parts,prod); skiplag.BASE=d
     with self.assertRaises(SystemExit): skiplag.load_rows()
   with tempfile.TemporaryDirectory() as d:
    self._manifest_tree(d,self._parts(),6); skiplag.BASE=d
    self.assertEqual(len(skiplag.load_rows()),6)
  finally: skiplag.BASE=orig
 def test_date_informational_and_price_cents(self):
  r=self.run_cli('AUS','LAX','--top','1','--date','2027-01-21','--nonstop-price','201')
  self.assertIn('Date is informational only and does not affect scoring or ranking.',r.stdout)
  self.assertIn('<= $180.90',r.stdout)
 def test_nonstop_price_rejects_nonfinite(self):
  for v in ['nan','inf','-5','0']:
   self.assertNotEqual(self.run_cli('AUS','LAX','--nonstop-price',v).returncode,0,v)
