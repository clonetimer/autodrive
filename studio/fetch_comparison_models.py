"""Materialize exact previously trained DAgger 200k weights only."""
import argparse,zipfile,hashlib
from pathlib import Path
from comparison import *
from audit_p1_replay import fetch
def main():
    p=argparse.ArgumentParser();p.add_argument("--models",type=Path,required=True);p.add_argument("--archives",type=Path,required=True);a=p.parse_args()
    a.archives.mkdir(parents=True,exist_ok=True)
    require(SOURCES["method"]=="dagger" and SOURCES["budget"]==200000 and SOURCES["source_run"]==46219905613,"wrong original source")
    for l,item in SOURCES["lineages"].items():
        with zipfile.ZipFile(fetch(item,a.archives)) as z:
            require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),"corrupt archive")
            r=json.loads(z.read("experiments/sota_imitation/result.json"))
            require(r["method"]=="dagger" and r.get("lineage",r.get("seed"))==int(l) and r["actual_training_steps"]==200000
                    and r["model_sha256"]==item["checkpoint_sha256"] and r["final_accessed"] is False and r["r1_holdout_accessed"] is False,"training provenance mismatch")
            blob=z.read(SOURCES["checkpoint_path"])
            require(hashlib.sha256(blob).hexdigest()==item["checkpoint_sha256"],"checkpoint hash mismatch")
            (a.models/l/"dagger.pt").write_bytes(blob)
    check_models(a.models);check_comparison_models(a.models);print("Nine R1 plus three original DAgger weights verified.")
if __name__=="__main__":main()
