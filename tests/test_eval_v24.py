import json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class StressEvalTests(unittest.TestCase):
 def test_seed_group_isolation_and_metric_arithmetic(self):
  r=json.loads((ROOT/"benchmark/eval_v24/report.json").read_text())
  s=r["seed_groups"];self.assertFalse(set(s["gallery"])&set(s["holdout"]));self.assertFalse(set(s["calibration"])&set(s["holdout"]))
  self.assertEqual(r["real_holdout_status"],"not available")
  self.assertEqual(r["splits"]["holdout"]["groups"],12)
  for split in r["splits"].values():
   for method in ("top1","guarded"):
    m=split[method];self.assertEqual(m["slots"],m["known"]+m["unknown"]);self.assertEqual(m["auto_confirmed"],0)
    self.assertEqual(m["external_calls"],0);self.assertAlmostEqual(m["precision"],m["correct"]/m["visible"],places=4)
    self.assertAlmostEqual(m["recall"],m["correct"]/m["known"],places=4)
 def test_manifest_split_hashes(self):
  m=json.loads((ROOT/"benchmark/eval_v24/manifest.json").read_text())
  self.assertEqual(len({p["seed"] for p in m}),16);self.assertEqual(len({p["patch_digest"] for p in m}),16)
