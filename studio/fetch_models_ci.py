"""Materialize only the original training checkpoint members."""
import argparse,os,subprocess,zipfile
from pathlib import Path
from contract import *
from comparison import check_comparison_models
def main():
    p=argparse.ArgumentParser();p.add_argument("--output",type=Path,required=True);p.add_argument("--archives",type=Path,required=True);a=p.parse_args()
    a.archives.mkdir(parents=True,exist_ok=True);a.output.mkdir(parents=True,exist_ok=True)
    for l,items in MANIFEST["archives"].items():
        out=a.output/l;out.mkdir(exist_ok=True)
        for key,r in items.items():
            f=a.archives/(str(r["id"])+".zip")
            if not f.is_file():subprocess.run(["curl","--silent","--show-error","--fail","--location","--retry","3","--header",
                "Authorization: Bearer "+os.environ["GH_TOKEN"],"--output",str(f),
                "https://api.github.com/repos/clonetimer/autodrive/actions/artifacts/"+str(r["id"])+"/zip"],check=True)
            require(sha(f)==r["sha256"],"原始训练归档哈希错误")
            with zipfile.ZipFile(f) as z:
                require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),"原始归档损坏")
                paths={"base":"experiments/r1_rebuild/capability/model.pt","curve":"experiments/r1_rebuild/curve/curve_route_adapter.pt"} if key=="base" else {"gpl":"experiments/r1_scale/train/iteration_2/adapter.pt"}
                for role,path in paths.items():(out/(role+".pt")).write_bytes(z.read(path))
    # The product package also ships the fixed DAgger comparison checkpoints.
    comparison=read(ROOT/"comparison_sources.json")
    for l,item in comparison["lineages"].items():
        archive=a.archives/(str(item["id"])+".zip")
        if not archive.is_file():
            subprocess.run(["curl","--silent","--show-error","--fail","--location","--retry","3","--header",
                "Authorization: Bearer "+os.environ["GH_TOKEN"],"--output",str(archive),
                "https://api.github.com/repos/clonetimer/autodrive/actions/artifacts/"+str(item["id"])+"/zip"],check=True)
        require(sha(archive)==item["sha256"],"DAgger 对照模型原始归档哈希错误")
        with zipfile.ZipFile(archive) as z:
            require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),"DAgger 对照归档损坏")
            (a.output/l/"dagger.pt").write_bytes(z.read(comparison["checkpoint_path"]))
    check_models(a.output);check_comparison_models(a.output)
    print("R1 anchors and fixed DAgger comparison checkpoints verified.")
if __name__=="__main__":main()
