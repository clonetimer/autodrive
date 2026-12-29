"""Additional paired reference with K traffic fixed for both ego planners."""

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_k import campaign as c


def worker(item):
    with patch.object(c.simulation, "CooperativePlanner", c.RiskPlanner):
        return c.audit.job(item)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["run", "verify"])
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    folder = args.root / "matched"
    manifest = args.root / "manifest.json"
    digest = c.audit.sha(manifest)
    data = c.audit.read(manifest)
    assert (
        data["inputs"] == c.draw(data["token"]) and data["sources"] == c.fingerprint()
    )
    if args.mode == "run":
        folder.mkdir()
    jobs = [
        (folder, "roads", k, p, args.mode) for k, p in data["inputs"]["roads"].items()
    ]
    with ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=1) as pool:
        result = dict(pool.map(worker, jobs))
    assert c.audit.sha(manifest) == digest and data["sources"] == c.fingerprint()
    assert set(folder.glob("*.json.gz")) == {folder / (k + ".json.gz") for k in result}
    doc = {"campaign": digest, "script": c.audit.sha(Path(__file__)), "results": result}
    if args.mode == "run":
        c.audit.publish(folder / "summary.json", doc)
    assert c.audit.read(folder / "summary.json") == doc
    print(
        "J ego with K traffic:", sum(m["ok"] for m in result.values()), "/", len(result)
    )
    return int(not all(m["ok"] for m in result.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    sys.exit(main())
