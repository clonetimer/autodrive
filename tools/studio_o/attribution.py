"""Cross the controllers and traffic on the four disclosed roads only."""

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_o import campaign as c

CASES = ("98008", "84010", "93001", "91000")
EXTRA = {
    "n_on_o": (c.StablePlanner, c.flow_o23),
    "o_on_k": (c.IntegratedPlanner, c.flow_k23),
}


def cross(job):
    directory, name, k, mode, params = job
    planner, traffic = EXTRA[name]
    with (
        patch.object(c.simulation, "CooperativePlanner", planner),
        patch.object(c.simulation, "flow_k23", traffic),
    ):
        _, m = c.audit.job((directory, "roads", k, params, mode))
        return m


def directory(root, arm, k, mode, record):
    """Read identical archived trajectories once, while retaining all scores."""
    original = root / "study_o23" / arm
    name = f"{k}.json.gz"
    if mode == "run" or (original / name).is_file():
        return original
    expected = record["results"][arm][k]["trace_sha256"]
    for candidate in (root / "round_n23", root / "round_o23"):
        if (candidate / name).is_file() and c.audit.sha(candidate / name) == expected:
            return candidate
    raise FileNotFoundError(original / name)


def execute(root, mode, workers):
    inputs = c.regression()["roads"]
    folder = root / "study_o23"
    info = folder / "study.json"
    record = None
    if mode == "run":
        folder.mkdir()
        for arm in EXTRA:
            (folder / arm).mkdir()
        before = c.fingerprint()
    else:
        record = c.audit.read(info)
        assert record["sources"] == c.fingerprint()
        before = record["sources"]
    jobs = [
        (directory(root, arm, k, mode, record), arm, k, mode, inputs[k])
        for k in CASES
        for arm in EXTRA
    ]
    with ProcessPoolExecutor(max_workers=workers, max_tasks_per_child=1) as pool:
        metrics = list(pool.map(cross, jobs))
    assert before == c.fingerprint()
    results = {arm: {} for arm in EXTRA}
    for (_, arm, k, _, _), score in zip(jobs, metrics, strict=True):
        results[arm][k] = score
    study = {"sources": before, "results": results}
    if mode == "run":
        c.audit.publish(info, study)
        return
    assert record == study
    baseline = c.audit.read(c.BASELINE)
    candidate = c.audit.read(root / "round_o23/regression.json")["results"]
    for k in CASES:
        for name, scores in {
            "n_on_k": baseline,
            **results,
            "o_on_o": candidate,
        }.items():
            source = (
                directory(root, name, k, mode, record)
                if name in EXTRA
                else root / {"n_on_k": "round_n23", "o_on_o": "round_o23"}[name]
            )
            m = scores[k]
            assert c.audit.sha(source / f"{k}.json.gz") == m["trace_sha256"]
            print(
                k,
                name,
                m["trace_sha256"][:12],
                m["ok"],
                m["frames"],
                m["interaction_metrics"]["thirds"][-1]["moves"],
                round(m["rear_gap_m"], 3),
                m["ego_counts"].get("abort", 0),
                round(m["quality"]["brake_jerk_peak"], 3),
            )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("run", "verify"))
    p.add_argument("root", type=Path)
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    execute(args.root.resolve(), args.mode, args.workers)
