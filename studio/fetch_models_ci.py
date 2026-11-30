"""Materialize only the original training checkpoint members."""
import argparse,os,subprocess,zipfile
from pathlib import Path
from contract import *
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
    check_models(a.output);print("9 exact original weights verified.")
if __name__=="__main__":main()
