"""Byte-verified input for read-only P2 UX acceptance."""
import argparse,hashlib,io,shutil,subprocess,sys,zipfile
from pathlib import Path
from contract import *
from audit_p1_replay import fetch,extract
from replay import build_replay
def main():
    p=argparse.ArgumentParser()
    for k in ("archives","work","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.archives.mkdir(parents=True,exist_ok=True);a.work.mkdir(parents=True,exist_ok=True);a.output.mkdir(parents=True,exist_ok=True)
    require(not any(a.work.iterdir()),"choose empty work")
    src=read(ROOT/"p2_ux_sources.json")
    require(src["source_head"]=="2682a9d32d35bc5cc7ee1c011076d3b96884e304" and src["source_run"]==46370624900,"source changed")
    with zipfile.ZipFile(fetch(src["live"],a.archives)) as z:extract(z,a.work)
    with zipfile.ZipFile(fetch(src["package"],a.archives)) as z:
        require(z.testzip() is None,"bad package archive");raw=z.read("AutoDrive_R1_Studio_P2.zip")
    require(hashlib.sha256(raw).hexdigest()==src["package"]["inner_sha256"],"package bytes changed")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:extract(z,a.work/"package")
    pkg=a.work/"package/AutoDrive_R1_Studio";check_models(pkg/"models")
    r=read(a.work/"studio/P2_SCENE_INTEGRATION.json")
    require(r==read(pkg/"P2_SCENE_INTEGRATION.json") and r["scene_summary"]["frames"]==1058
            and r["run"]["world_steps"]==1058 and r["reserved_access"] is False and r["training"] is False,"unexpected live result")
    new=build_replay(a.work/"studio_runs"/r["run_id"])
    require(new["world_steps"]==1058 and new["map_geometry_available"] and new["other_vehicle_geometry_available"],"scene not verified")
    prior=a.work/"prior";subprocess.run([sys.executable,str(ROOT/"audit_p1_replay.py"),"--archives",str(a.archives),
        "--work",str(prior),"--output",str(a.output/"prior")],check=True)
    olddirs=[f for f in (prior/"studio_runs").iterdir() if (f/"request.json").is_file()]
    require(len(olddirs)==1,"wrong prior record roster")
    old=olddirs[0];shutil.copytree(old,a.work/"studio_runs"/old.name)
    require(not build_replay(a.work/"studio_runs"/old.name)["map_geometry_available"],"legacy has fabricated map")
    write(a.output/"archive_acceptance.json",{"schema":"r1_studio_p2_ux_archives_v1","source":src,"new_run":r["run_id"],"old_run":old.name,
        "new_frames":1058,"old_frames":1635,"original_weights_verified":9,"new_simulation_steps":0,"reserved_access":False})
    shutil.copytree(pkg/"models",ROOT/"models",dirs_exist_ok=True);check_models(ROOT/"models")
    shutil.copyfile(pkg/"P2_SCENE_INTEGRATION.json",ROOT/"P2_SCENE_INTEGRATION.json")
    shutil.copyfile(pkg/"P2_BROWSER_ACCEPTANCE.json",ROOT/"P2_BROWSER_ACCEPTANCE.json")
if __name__=="__main__":main()
