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
