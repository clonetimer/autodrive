import tempfile,unittest
from pathlib import Path
from unittest.mock import Mock, patch
from contract import *
from live import *
from scene_record import SceneRecorder

def sample(run_id="a"*24):
    frame={"step":3,"time":.3,"ego":{"id":"agent0","x":1.,"y":2.,"yaw":.1,"speed":3.,"length":4.,"width":1.8},
           "traffic":[],"route":[[1.,2.],[4.,2.]],"action":[.1,.2],
           "collision":False,"out_of_road":False,"success":False,"terminated":False,"truncated":False}
    return {"schema":LEGACY_LIVE_SCHEMA,"run_id":run_id,"source_commit":SOURCE_COMMIT,"source_tree":SOURCE_TREE,
            "backend":"metadrive","status":"running","episode_seed":57000,"step":3,"time":.3,
            "map_file":LEGACY_MAP_FILE,"map":{"features":[{"id":"lane"}]},"latest":frame,"trail":[frame],
            "events":{k:frame[k] for k in ("collision","out_of_road","success","terminated","truncated")}}

class LiveTests(unittest.TestCase):
    def test_map_matches_snapshot_when_next_episode_starts_during_read(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / ("a" * 24)
            folder.mkdir()
            first_map = {"features": [{"id": "first-lane"}]}
            second_map = {"features": [{"id": "second-lane"}]}
            recorder = SceneRecorder(Mock(), folder, request("101", "curve_tracking"))
            with patch("scene_record.capture_map", side_effect=[first_map, second_map]):
                recorder.reset(seed=57000)
                frame = sample()["latest"]
                recorder.current["frames"].append(frame)
                recorder.publish_live(frame)

                def read_with_episode_change(path):
                    contents = read(path)
                    if path == folder / LIVE_FILE:
                        recorder.reset(seed=57001)
                    return contents

                with patch("live.read", side_effect=read_with_episode_change):
                    previous = read_live(folder, folder.name, "running")
                self.assertEqual(previous["episode_seed"], 57000)
                self.assertEqual(previous["map"], first_map)

                recorder.current["frames"].append(frame)
                recorder.publish_live(frame)
                current = read_live(folder, folder.name, "running")
                self.assertEqual(current["episode_seed"], 57001)
                self.assertEqual(current["map"], second_map)
                self.assertNotEqual(previous["map_file"], current["map_file"])

    def test_changed_episode_map_has_no_live_geometry(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / ("a" * 24)
            folder.mkdir()
            recorder = SceneRecorder(Mock(), folder, request("101", "curve_tracking"))
            with patch("scene_record.capture_map", return_value={"features": [{"id": "first-lane"}]}):
                recorder.reset(seed=57000)
            frame = sample()["latest"]
            recorder.current["frames"].append(frame)
            recorder.publish_live(frame)
            snapshot = read(folder / LIVE_FILE)
            write(folder / snapshot["map_file"], {"features": [{"id": "different-lane"}]})
            with self.assertRaisesRegex(Blocked, "live map integrity mismatch"):
                read_live(folder, folder.name, "running")

    def test_valid_snapshot_and_read(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);d=sample();write(p/LEGACY_MAP_FILE,d["map"]);d.pop("map");write(p/LIVE_FILE,d)
            r=read_live(p,"a"*24,"running")
            self.assertTrue(r["available"]);self.assertEqual(r["step"],3)
    def test_recorder_publishes_live_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)/("a"*24);folder.mkdir()
            recorder=SceneRecorder(Mock(),folder,request("101","curve_tracking"))
            frame=sample()["latest"]
            with patch("scene_record.capture_map",return_value={"features":[{"id":"lane"}]}):
                recorder.reset(seed=57000)
            recorder.current["frames"].append(frame)
            recorder.publish_live(frame)
            snapshot=read_live(folder,folder.name,"running",include_map=False)
            self.assertEqual(snapshot["latest"]["action"],[.1,.2])
            self.assertEqual(snapshot["map_sha256"],sha(folder/snapshot["map_file"]))
            self.assertNotIn("map",snapshot)
            snapshot["map_file"]=live_map_filename(57001)
            with self.assertRaisesRegex(Blocked,"live map reference invalid"):
                validate_live(snapshot,folder.name)
    def test_frame_poll_does_not_repeat_map_geometry(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);snap=sample();write(p/LEGACY_MAP_FILE,snap["map"]);snap.pop("map");write(p/LIVE_FILE,snap)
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
            d=sample();write(p/LEGACY_MAP_FILE,d["map"]);d.pop("map");write(p/LIVE_FILE,d)
            self.assertEqual(read_live(p,"a"*24,"cancelled")["status"],"cancelled")
    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);target=root/"target";target.mkdir();d=sample();write(target/LEGACY_MAP_FILE,d["map"]);d.pop("map");write(target/LIVE_FILE,d)
            link=root/"link";link.symlink_to(target,target_is_directory=True)
            with self.assertRaises(Blocked):read_live(link,"a"*24,"running")

if __name__=="__main__":unittest.main()
