"""Pin original P1 artifact bytes; real replay UI tests without new simulation."""
import argparse,copy,hashlib,io,json,os,subprocess,sys, tempfile,unittest,zipfile
from pathlib import Path,PurePosixPath
from contract import *
from replay import build_replay
SOURCE=read(ROOT/"p2_replay_sources.json")
def fetch(item,archives):
    p=archives/(str(item["id"])+".zip")
    if not p.exists():
        subprocess.run(["curl","--silent","--show-error","--fail","--location","--retry","3",
            "--header","Authorization: Bearer "+os.environ["GH_TOKEN"],
            "--output",str(p),"https://api.github.com/repos/clonetimer/autodrive/actions/artifacts/"+str(item["id"])+"/zip"],check=True)
    require(sha(p)==item["sha256"],"P1 archive hash mismatch")
    return p
def extract(z,dst):
    names=z.namelist()
    require(z.testzip() is None and len(names)==len(set(names)) and all(not PurePosixPath(n).is_absolute() and ".." not in PurePosixPath(n).parts and "\\" not in n for n in names),"bad archive")
    z.extractall(dst)
def main():
    p=argparse.ArgumentParser()
    for k in ("archives","work","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.archives.mkdir(parents=True,exist_ok=True);a.work.mkdir(parents=True,exist_ok=True);a.output.mkdir(parents=True,exist_ok=True)
    require(not any(a.work.iterdir()),"choose empty work directory")
    with zipfile.ZipFile(fetch(SOURCE["evidence"],a.archives)) as z:extract(z,a.work)
    with zipfile.ZipFile(fetch(SOURCE["package"],a.archives)) as z:
        require(z.testzip() is None,"bad package");raw=z.read("AutoDrive_R1_Studio_P1.zip")
    require(hashlib.sha256(raw).hexdigest()==SOURCE["package"]["inner_sha256"],"P1 inner ZIP mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:extract(z,a.work/"package")
    models=a.work/"package/AutoDrive_R1_Studio/models";check_models(models)
    receipt=read(a.work/"studio/P1_INTEGRATION.json")
    require(receipt["source_commit"]==SOURCE_COMMIT and receipt["model_hashes"]==ANCHORS
            and receipt["doctor"]["real_steps"]==1 and receipt["run"]["world_steps"]==1635
            and receipt["reserved_access"] is False and receipt["training"] is False,"unexpected P1 evidence")
    runs=a.work/"studio_runs";dirs=[x for x in runs.iterdir() if (x/"request.json").is_file()]
    require(len(dirs)==1,"wrong P1 run roster")
    folder=dirs[0];r=build_replay(folder)
    require([e["seed"] for e in r["episodes"]]==[57000,57001,57002] and r["world_steps"]==1635
            and r["map_geometry_available"] is False and r["simulation_executed"] is False,"wrong replay")
    # Preserve original files; negative tests use a temporary copy.
    import shutil
    with tempfile.TemporaryDirectory() as tmp:
        f=Path(tmp)/"case";shutil.copytree(folder,f)
        original=read(f/"trajectories.json")
        for field,value in (("step",2),("x",None),("safety_intervention",True),("seed",65000)):
            bad=copy.deepcopy(original);bad[0][field]=value;write(f/"trajectories.json",bad)
            try:build_replay(f)
            except (ValueError,KeyError):pass
            else:raise AssertionError("tamper accepted: "+field)
        write(f/"trajectories.json",original)
        receipt_bad=read(f/"receipt.json");receipt_bad["status"]="cancelled";write(f/"receipt.json",receipt_bad)
        try:build_replay(f)
        except Blocked:pass
        else:raise AssertionError("cancelled replay accepted")
    result={"schema":"r1_studio_p2_archive_acceptance_v1","source":SOURCE,"run_id":folder.name,
            "episodes":len(r["episodes"]),"frames":r["world_steps"],"trajectory_sha256":r["trajectory_sha256"],
            "tamper_checks":5,"original_weights_verified":9,"new_simulation_steps":0,"training":False,"reserved_access":False}
    write(a.output/"replay_acceptance.json",result);print(json.dumps(result,indent=2))
if __name__=="__main__":main()
