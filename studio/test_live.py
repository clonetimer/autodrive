import tempfile,unittest
from pathlib import Path
from contract import *
from live import *
from scene_record import SceneRecorder

def sample(run_id="a"*24):
    frame={"step":3,"time":.3,"ego":{"id":"agent0","x":1.,"y":2.,"yaw":.1,"speed":3.,"length":4.,"width":1.8},
           "traffic":[],"route":[[1.,2.],[4.,2.]],"action":[.1,.2],
           "collision":False,"out_of_road":False,"success":False,"terminated":False,"truncated":False}
    return {"schema":LIVE_SCHEMA,"run_id":run_id,"source_commit":SOURCE_COMMIT,"source_tree":SOURCE_TREE,
            "backend":"metadrive","status":"running","episode_seed":57000,"step":3,"time":.3,
            "map_file":LIVE_MAP_FILE,"map":{"features":[{"id":"lane"}]},"latest":frame,"trail":[frame],
            "events":{k:frame[k] for k in ("collision","out_of_road","success","terminated","truncated")}}

class LiveTests(unittest.TestCase):
    def test_valid_snapshot_and_read(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);d=sample();write(p/LIVE_MAP_FILE,d["map"]);d.pop("map");write(p/LIVE_FILE,d)
            r=read_live(p,"a"*24,"running")
            self.assertTrue(r["available"]);self.assertEqual(r["step"],3)
    def test_recorder_publishes_live_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/("a"*24);folder.mkdir()
            recorder=SceneRecorder(None,folder,request("101","curve_tracking"))
            frame=sample()["latest"]
            recorder.current={"seed":57000,"map":{"features":[{"id":"lane"}]},"frames":[frame]}
            write(folder/LIVE_MAP_FILE,recorder.current["map"])
            recorder.publish_live(frame)
            self.assertEqual(read_live(folder,folder.name,"running")["latest"]["action"],[.1,.2])
    def test_frame_poll_does_not_repeat_map_geometry(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);snap=sample();write(p/LIVE_MAP_FILE,snap["map"]);snap.pop("map");write(p/LIVE_FILE,snap)
            r=read_live(p,"a"*24,"running",include_map=False)
            self.assertNotIn("map",r);self.assertEqual(r["step"],3)
    def test_wrong_run_source_and_order_rejected(self):
        for mutate in (
            lambda x:x.update(run_id="b"*24),
            lambda x:x.update(source_tree="wrong"),
            lambda x:x.update(step=4),
            lambda x:x["trail"].append(dict(x["trail"][0])),
            lambda x:x["latest"].update(action=[2.,0.])
        ):
            d=sample();mutate(d)
            with self.assertRaises(Blocked):validate_live(d,"a"*24)
    def test_missing_file_is_waiting_and_terminal_status_propagates(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            self.assertEqual(read_live(p,"a"*24,"running")["reason"],"waiting")
            d=sample();write(p/LIVE_MAP_FILE,d["map"]);d.pop("map");write(p/LIVE_FILE,d)
            self.assertEqual(read_live(p,"a"*24,"cancelled")["status"],"cancelled")
    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);target=root/"target";target.mkdir();d=sample();write(target/LIVE_MAP_FILE,d["map"]);d.pop("map");write(target/LIVE_FILE,d)
            link=root/"link";link.symlink_to(target,target_is_directory=True)
            with self.assertRaises(Blocked):read_live(link,"a"*24,"running")

if __name__=="__main__":unittest.main()
