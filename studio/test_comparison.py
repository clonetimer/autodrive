import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from comparison import *
from studio import Studio
class ComparisonTests(unittest.TestCase):
    def test_all_scenes_and_methods(self):
        for l in ANCHORS:
            for s in PROFILES:
                r=compare_request(l,s)
                self.assertEqual(r["methods"],["r1","base","curve","dagger"])
                self.assertFalse(r["request"]["reserved_access"])
        with self.assertRaises(Blocked):compare_request("101","sota_final")
        with self.assertRaises(Blocked):weights("101","unregistered")
    def test_missing_dagger(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(Blocked):check_comparison_models(t)
    def test_catastrophe_union_and_all_rows(self):
        rows=[dict(success=False,collision=True,out_of_road=True,truncated=False,route_completion=.2,avg_speed_mps=1),
              dict(success=True,collision=False,out_of_road=False,truncated=False,route_completion=1.,avg_speed_mps=5)]
        m=summarize_rows(rows);self.assertEqual(m["n"],2);self.assertEqual(m["catastrophic"],1)
        self.assertEqual(m["success"],1);self.assertAlmostEqual(m["mean_completion"],.6)
    def test_compare_gate(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);a=Studio(p/"engine",p/"models",p/"runs")
            with patch.object(a,"precheck",return_value={}):
                with self.assertRaises(Blocked):a.start("compare","101","curve_tracking")
                a.doctor="verified"
                with self.assertRaises(Blocked):a.start("compare","101","sota_final")
                with self.assertRaises(Blocked):a.start("compare","101","curve_tracking")
    def test_reports_roundtrip(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);req=request("101","curve_tracking");write(p/"request.json",req)
            arms=[]
            for m in METHODS:
                folder=p/m;folder.mkdir()
                for n in ARM_FILES:(folder/n).write_text("fixture",encoding="utf-8")
                ep=[dict(seed=s,success=False,collision=False,out_of_road=False,truncated=True,route_completion=.2,avg_speed_mps=2.) for s in req["profile"]["seeds"]]
                arms.append(dict(method=m,name=METHODS[m],summary=summarize_rows(ep),episodes=ep,world_steps=9))
            d=dict(request=compare_request("101","curve_tracking"),arms=arms,unique_seeds=req["profile"]["seeds"])
            exports(p,d)
            self.assertEqual(read(p/"comparison.json"),d)
            with zipfile.ZipFile(p/"comparison_evidence.zip") as z:self.assertIsNone(z.testzip());self.assertEqual(set(z.namelist()),{*EXPORTS[:-1],"request.json",*(m+"/"+n for m in METHODS for n in ARM_FILES)})
if __name__=="__main__":unittest.main()
