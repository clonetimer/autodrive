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
    def test_same_seed_trajectory_overlay_uses_archived_world_coordinates(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);write(p/"request.json",request("101","curve_tracking"))
            for method in METHODS:
                folder=p/method;folder.mkdir()
                write(folder/"trajectories.json",[
                    {"seed":57001,"step":1,"backend":"metadrive","agent":"agent0","x":1.0,"y":2.0,"yaw":0.1,"time":0.1,"speed":2.5,"action":[0.1,0.2]},
                    {"seed":57001,"step":2,"backend":"metadrive","agent":"agent0","x":2.0,"y":3.0,"collision":method=="r1","time":0.2,"speed":3.5,"action":[0.2,0.3]},
                    {"seed":57002,"step":1,"backend":"metadrive","agent":"agent0","x":8.0,"y":9.0}
                ])
            with patch("comparison.load_comparison",return_value={"unique_seeds":[57001,57002]}):
                overlay=trajectory_overlay(p,57001)
                self.assertEqual(overlay["seed"],57001)
                self.assertEqual([a["method"] for a in overlay["arms"]],list(METHODS))
                self.assertEqual(overlay["arms"][0]["points"][1]["x"],2.0)
                self.assertEqual(overlay["arms"][0]["points"][1]["speed"],3.5)
                self.assertEqual(overlay["arms"][0]["points"][1]["action"],[0.2,0.3])
                with self.assertRaises(Blocked):trajectory_overlay(p,99999)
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
                for n in ARM_FILES:
                    if n!="trajectories.json":(folder/n).write_text("fixture",encoding="utf-8")
                trajectory=[]
                for seed in req["profile"]["seeds"]:
                    trajectory.extend([
                        {"seed":seed,"step":1,"backend":"metadrive","agent":"agent0","x":float(seed%10),"y":0.0,"time":0.1,"collision":False,"out_of_road":False},
                        {"seed":seed,"step":2,"backend":"metadrive","agent":"agent0","x":float(seed%10)+1.0,"y":1.0,"time":0.2,"collision":False,"out_of_road":False,"truncated":True}
                    ])
                write(folder/"trajectories.json",trajectory)
                ep=[dict(seed=s,success=False,collision=False,out_of_road=False,truncated=True,route_completion=.2,avg_speed_mps=2.) for s in req["profile"]["seeds"]]
                arms.append(dict(method=m,name=METHODS[m],component_sha256=weights("101",m),env_config={"backend":"metadrive","observation":"state_v4"},summary=summarize_rows(ep),episodes=ep,world_steps=6))
            d=dict(request=compare_request("101","curve_tracking"),arms=arms,unique_seeds=req["profile"]["seeds"])
            exports(p,d)
            self.assertEqual(read(p/"comparison.json"),d)
            report=(p/"comparison.html").read_text(encoding="utf-8")
            self.assertIn("Seed "+str(req["profile"]["seeds"][0]),report)
            self.assertIn("世界坐标轨迹",report)
            self.assertIn("DAgger 200k",report)
            self.assertIn("可复现性与来源",report)
            self.assertIn(SOURCE_COMMIT,report)
            self.assertIn("组件权重 SHA-256",report)
            for method in METHODS:
                self.assertIn(weights("101",method)[next(iter(weights("101",method)))],report)
            with zipfile.ZipFile(p/"comparison_evidence.zip") as z:self.assertIsNone(z.testzip());self.assertEqual(set(z.namelist()),{*EXPORTS[:-1],"request.json",*(m+"/"+n for m in METHODS for n in ARM_FILES)})
if __name__=="__main__":unittest.main()
