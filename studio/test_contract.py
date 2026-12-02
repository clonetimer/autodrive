import pathlib,tempfile,unittest
from unittest.mock import patch
from contract import *
from studio import Studio
class ContractTests(unittest.TestCase):
    def test_roster(self):
        self.assertEqual(len(PROFILES),9)
        self.assertEqual(sorted(s for p in PROFILES.values() for s in p["seeds"]),list(range(57000,57015))+list(range(57050,57062)))
        for l in ANCHORS:
            for k in PROFILES:
                r=request(l,k);self.assertFalse(r["reserved_access"]);self.assertFalse(r["route_assist"]);self.assertFalse(r["safety_supervisor"])
        for l,k in (("101","sota_final"),("../","curve_tracking"),("101","r1_release")):
            with self.assertRaises(Blocked):request(l,k)
    def test_custom_experiment_parameters_are_bounded_and_noncanonical(self):
        r=custom_request("101","dense_progress",traffic_density=.32,target_speed=12.5,
                         max_steps=900,seed_start=58000,episode_count=4)
        self.assertEqual(r["schema"],"r1_studio_custom_request_v1")
        self.assertEqual(r["profile"]["seeds"],[58000,58001,58002,58003])
        self.assertEqual(r["profile"]["density"],.32)
        self.assertEqual(r["profile"]["speed"],12.5)
        self.assertEqual(r["profile"]["steps"],900)
        self.assertEqual(r["evaluation_class"],"exploratory_noncanonical")
        self.assertFalse(r["route_assist"]);self.assertFalse(r["safety_supervisor"])
        self.assertFalse(r["training"]);self.assertFalse(r["reserved_access"])
        for params in (
            dict(traffic_density=.46,target_speed=12,max_steps=500,seed_start=58000,episode_count=1),
            dict(traffic_density=.2,target_speed=21,max_steps=500,seed_start=58000,episode_count=1),
            dict(traffic_density=.2,target_speed=12,max_steps=99,seed_start=58000,episode_count=1),
            dict(traffic_density=.2,target_speed=12,max_steps=500,seed_start=57000,episode_count=1),
            dict(traffic_density=.2,target_speed=12,max_steps=500,seed_start=58000,episode_count=6)):
            with self.assertRaises(Blocked):custom_request("101","dense_progress",**params)
        self.assertNotEqual(r,request("101","dense_progress"))
    def test_custom_start_persists_exploration_request(self):
        class Proc:
            def poll(self):return None
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);app=Studio(root/"engine",root/"models",root/"runs");app.doctor="d"*24
            with patch.object(app,"precheck",return_value={}),patch("studio.subprocess.Popen",return_value=Proc()) as popen,patch("studio.threading.Thread") as thread:
                started=app.start("custom-run","101","dense_progress",custom_parameters={
                    "traffic_density":.3,"target_speed":11.,"max_steps":500,"seed_start":58010,"episode_count":2})
            self.assertEqual(started["status"],"running")
            folder=app.folder(started["id"]);req=read(folder/"request.json")
            self.assertEqual(req["evaluation_class"],"exploratory_noncanonical")
            self.assertEqual(req["profile"]["seeds"],[58010,58011])
            self.assertEqual(read(folder/"receipt.json")["kind"],"custom-run")
            self.assertIn("--kind",popen.call_args.args[0]);self.assertIn("custom-run",popen.call_args.args[0])
            thread.return_value.start.assert_called_once()
    def test_bad_model(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(Blocked):check_models(d)
            p=pathlib.Path(d)/"101";p.mkdir();(p/"base.pt").write_text("fake")
            with self.assertRaises(Blocked):check_models(d)
    def test_source(self):
        with patch("contract.git",side_effect=[SOURCE_COMMIT,SOURCE_TREE,""]):
            with tempfile.TemporaryDirectory() as d:
                p=pathlib.Path(d)/"src/navigation";p.mkdir(parents=True);(p/"gated_longitudinal_adapter.py").touch()
                self.assertEqual(check_source(d)["commit"],SOURCE_COMMIT)
        with patch("contract.git",return_value="wrong"):
            with self.assertRaises(Blocked):check_source(".")
    def test_gate_and_path(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);a=Studio(root/"engine",root/"models",root/"runs")
            with patch.object(a,"precheck",return_value={}):
                with self.assertRaises(Blocked):a.start("run","101","curve_tracking")
            with self.assertRaises(Blocked):a.folder("../")
            with self.assertRaises(Blocked):a.stop()
            with self.assertRaises(Blocked):Studio(root/"engine",root/"models",root/"engine"/"runs")
    def test_write_retries_transient_windows_replace_lock(self):
        original=pathlib.Path.replace
        calls={"count":0}
        def flaky_replace(path,target):
            calls["count"]+=1
            if calls["count"]<3:raise PermissionError("simulated Windows sharing violation")
            return original(path,target)
        with tempfile.TemporaryDirectory() as d:
            target=pathlib.Path(d)/"live.json"
            with patch.object(pathlib.Path,"replace",new=flaky_replace):
                write(target,{"step":3})
            self.assertEqual(read(target),{"step":3})
            self.assertEqual(calls["count"],3)
            self.assertEqual(list(pathlib.Path(d).glob("*.tmp")),[])
    def test_interrupted_not_complete(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);f=root/"runs"/("a"*24);f.mkdir(parents=True)
            write(f/"receipt.json",{"id":f.name,"status":"running"})
            Studio(root/"engine",root/"models",root/"runs")
            self.assertEqual(read(f/"receipt.json")["status"],"failed")
if __name__=="__main__":unittest.main()
