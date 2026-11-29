"""Read-only audit of the exact archived P3 evaluation; never run a simulator."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/r1_gpl_v43_p3_archive_sources.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def stage_zip(item, destination, archives):
    archive = archives / f"{item['id']}.zip"
    if not archive.is_file():
        token = os.environ["GH_TOKEN"]
        url = f"https://api.github.com/repos/clonetimer/autodrive/actions/artifacts/{item['id']}/zip"
        process = subprocess.run(["curl","--silent","--show-error","--fail","--location","--retry","3",
                                  "--header",f"Authorization: Bearer {token}",
                                  "--header","Accept: application/vnd.github+json",
                                  "--output",str(archive),url], check=False)
        require(process.returncode == 0, f"artifact {item['id']} download failed")
    require(hashlib.sha256(archive.read_bytes()).hexdigest() == item["sha256"],
            f"artifact {item['id']} byte SHA-256 mismatch")
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        require(len(names) == len(set(names)), "duplicate ZIP entry")
        require(all(not PurePosixPath(n).is_absolute() and ".." not in PurePosixPath(n).parts
                    and "\\" not in n for n in names), "unsafe ZIP path")
        require(sum(info.file_size for info in z.infolist()) < 50_000_000, "unexpected archive size")
        z.extractall(destination)
    print(f"Verified artifact {item['id']} {item['sha256']}", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archives", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    sources = json.loads(SOURCE.read_text(encoding="utf-8"))
    require(sources["evaluation_run"] == 46259834794 and sources["training_run"] == 46258361492,
            "wrong frozen source run")
    names = {f"r1-gpl-v43-dev-{l}-{arm}-{suite}" for l in (101,202,303)
             for arm in ("v42","directional_gate","brake_tail","combined")
             for suite in ("capability","interaction")}
    rows = sources["evaluations"]
    require(len(rows) == 24 and {r["name"] for r in rows} == names
            and len({r["id"] for r in rows}) == 24, "incomplete archive roster")
    a.archives.mkdir(parents=True, exist_ok=True)
    require(not a.work.exists() or not any(a.work.iterdir()), "choose an empty work directory")
    a.work.mkdir(parents=True, exist_ok=True)
    for item in rows:
        stage_zip(item, a.work / "evaluations" / item["name"], a.archives)
    stage_zip(sources["training"], a.work / "training", a.archives)
    subprocess.run([sys.executable, str(ROOT/"scripts/aggregate_r1_gpl_v43_dev.py"),
                    "--input-root",str(a.work/"evaluations"),
                    "--training-summary",str(a.work/"training/r1_gpl_v43_training_summary.json"),
                    "--output",str(a.output)], check=True)
    result = json.loads(a.output.read_text(encoding="utf-8"))
    result["source_receipt"] = sources
    result["all_archive_bytes_verified"] = True
    result["new_rollouts_executed"] = 0
    result["new_training_performed"] = False
    a.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({"rollouts_total":result["rollouts_total"],"world_steps":result["world_steps_total"],
                      "per_lineage":result["per_lineage"],"failure_roster":result["failure_roster"],
                      "gates":result["provisional_gates"],
                      "interaction_contrasts":{k:{m:v["interaction"]["paired_deltas"][m]
                                                   for m in ("success","catastrophic")}
                                               for k,v in result["paired_contrasts_vs_frozen_v42"].items()},
                      "final_accessed":False}, indent=2))


if __name__ == "__main__":
    main()
