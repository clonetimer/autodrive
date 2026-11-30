"""Actual local HTTP and MetaDrive integration, not a performance test."""
import argparse,json,subprocess,sys,time,urllib.request,urllib.error
from pathlib import Path
from contract import *
from scene_record import load_scene
def main():
    p=argparse.ArgumentParser()
    for k in ("engine","models","workspace","receipt"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    proc=subprocess.Popen([sys.executable,str(ROOT/"studio.py"),"--engine",str(a.engine.resolve()),"--models",str(a.models.resolve()),
        "--workspace",str(a.workspace.resolve()),"--port","0","--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    try:
        url=proc.stdout.readline().strip();require(url.startswith("http://127.0.0.1:"),"local server failed")
        def call(path,body=None,token=None):
            headers={} if body is None else {"Content-Type":"application/json","X-Studio-Token":token or ""}
            req=urllib.request.Request(url+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
            with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)
        def blocked(path,body,token):
            try:call(path,body,token)
            except urllib.error.HTTPError as e:require(e.code==400,"unexpected error");return
            raise AssertionError("request not blocked")
        with urllib.request.urlopen(url,timeout=10) as r:require("AutoDrive R1 Studio" in r.read().decode(),"UI missing")
        s=call("/api/state");token=s["token"];require(len(s["profiles"])==9 and s["doctor"] is None,"bad initial state")
        blocked("/api/run",{"lineage":"101","scene":"curve_tracking"},token);blocked("/api/doctor",{},"wrong-token")
        def finish(i,seconds):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                r=call("/api/run/"+i)
                if r["status"]!="running":
                    require(r["status"]=="complete",str(r.get("error"))+"\n"+r.get("log_tail",""));return r
                time.sleep(.5)
            raise TimeoutError("HTTP task did not complete")
        doctor=finish(call("/api/doctor",{},token)["id"],180)
        require(doctor["result"]["real_steps"]==1,"missing real smoke")
        blocked("/api/run",{"lineage":"101","scene":"sota_final"},token)
        run=finish(call("/api/run",{"lineage":"202","scene":"intersection_stress"},token)["id"],900)
        require(run["result"]["world_steps"]>0 and len(run["result"]["episodes"])==3,"missing real evaluation")
        require([e["seed"] for e in run["result"]["episodes"]]==[57056,57057,57058],"wrong seeds")
        for n in ("episodes.csv","evaluation.json","trajectories.json","failure_traces.json","scene_record.json","scene.complete.json"):
            require(n in run["downloads"],"missing download")
            with urllib.request.urlopen(url+"/download/"+run["id"]+"/"+n,timeout=20) as r:require(len(r.read())>0,"empty download")
        r=call("/api/replay/"+run["id"])
        require(r["map_geometry_available"] and r["other_vehicle_geometry_available"] and r["world_steps"]==run["result"]["world_steps"],"scene replay missing")
        require(r["scene_summary"]["max_active_other_vehicles"]>0 and r["scene_summary"]["traffic_actor_frames"]>0,"no recorded traffic")
        write(a.receipt,{"schema":"r1_studio_p2_scene_http_v1","scene_summary":r["scene_summary"],"run_id":run["id"],"doctor":doctor["result"],"run":run["result"],
            "source_commit":SOURCE_COMMIT,"model_hashes":ANCHORS,"http_gates_verified":True,
            "reserved_access":False,"training":False,"browser_visual_review":False})
        print(json.dumps({"run_id":run["id"],"run":run["result"],"scene":r["scene_summary"]},ensure_ascii=False,indent=2))
    finally:
        proc.terminate()
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=="__main__":main()
