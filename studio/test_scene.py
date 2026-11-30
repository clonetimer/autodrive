import copy,tempfile,unittest
from pathlib import Path
from contract import *
from scene_record import *
def fixtures():
    req=request("101","curve_tracking")
    v={"id":"agent0","x":1.,"y":2.,"yaw":.1,"speed":3.,"length":4.,"width":1.8}
    m={"source":"MetaDrive.current_map.get_map_features","interval_m":2.,"raw_feature_count":2,"omitted_types":{},"features":[
       {"id":"lane","kind":"lane","type":"LANE","polygon":[[0.,0.],[10.,0.],[10.,4.],[0.,4.]],"polyline":[[0.,2.],[10.,2.]]},
       {"id":"line","kind":"marking","type":"LINE","polyline":[[0.,0.],[10.,0.]],"broken":False,"yellow":False}]}
    f={"step":1,"time":.1,"ego":v,"traffic":[dict(v,id="other",x=5.)],"route":[[1.,2.],[10.,2.]]}
    ts=[{"seed":s,"agent":"agent0","step":1,"time":.1,**{k:v[k] for k in ("x","y","yaw","speed")}} for s in req["profile"]["seeds"]]
    d={"schema":SCHEMA,"source_commit":SOURCE_COMMIT,"request":req,"backend":"metadrive","training":False,"reserved_access":False,
       "vehicle_source":"post_step_snapshot_active_BaseVehicle","episodes":[{"seed":s,"map":copy.deepcopy(m),"frames":[copy.deepcopy(f)]} for s in req["profile"]["seeds"]]}
    return req,d,ts
class SceneTest(unittest.TestCase):
    def test_alignment(self):
        req,d,ts=fixtures();r=validate_scene(d,req,ts)
        self.assertEqual(r["frames"],3);self.assertEqual(r["traffic_actor_frames"],3)
    def test_ego_and_time_mismatch(self):
        for field,value in (("x",3.),("speed",2.)):
            req,d,ts=fixtures();d["episodes"][0]["frames"][0]["ego"][field]=value
            with self.assertRaises(Blocked):validate_scene(d,req,ts)
        req,d,ts=fixtures();d["episodes"][0]["frames"][0]["time"]=.2
        with self.assertRaises(Blocked):validate_scene(d,req,ts)
    def test_duplicate_actor_and_invalid_map(self):
        req,d,ts=fixtures();d["episodes"][0]["frames"][0]["traffic"][0]["id"]="agent0"
        with self.assertRaises(Blocked):validate_scene(d,req,ts)
        req,d,ts=fixtures();d["episodes"][0]["map"]["features"][0]["polygon"]=[]
        with self.assertRaises(Blocked):validate_scene(d,req,ts)
    def test_archive_hash(self):
        req,d,ts=fixtures()
        with tempfile.TemporaryDirectory() as root:
            f=Path(root);write(f/SCENE_FILE,d);write(f/"request.json",req);write(f/"trajectories.json",ts)
            write(f/SCENE_MARKER,{"status":"complete","scene_sha256":sha(f/SCENE_FILE),
                "trajectory_sha256":sha(f/"trajectories.json"),"request_sha256":sha(f/"request.json"),"summary":validate_scene(d,req,ts)})
            self.assertEqual(load_scene(f,req)[1]["frames"],3)
            (f/SCENE_FILE).write_text("{}")
            with self.assertRaises(Blocked):load_scene(f,req)
if __name__=="__main__":unittest.main()
