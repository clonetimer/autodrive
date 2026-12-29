"""Attribute a disclosed blind result. No retuning or substitution of test results."""

import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.studio_q import campaign as c
from finish_q23 import FinishMixin
from intent_q23 import WithdrawalPolicy
from navigation_q23 import NavigationMixin
from precaution_q23 import Precaution


class OnsetOnly(Precaution, c.p.CorridorPlanner):
    pass


class NoOnset(FinishMixin, NavigationMixin, WithdrawalPolicy, c.p.CorridorPlanner):
    pass


def review(path, score):
    assert c.audit.sha(path) == score["trace_sha256"]
    with gzip.open(path) as stream:
        data = json.load(stream)
    rows = data["rows"]
    finish = data["route"]["finish"]
    assert len(rows) == score["frames"] and rows[-1][0] >= finish
    last_ahead = max(
        (i for i, r in enumerate(rows) if any(x[0] > 0 for x in r[9])), default=-1
    )
    parts = []
    for j in range(12):
        frames = [
            (i, r) for i, r in enumerate(rows) if min(11, int(12 * r[0] / finish)) == j
        ]
        parts.append(
            dict(
                end_frame=frames[-1][0],
                end_m=frames[-1][1][0],
                mean_speed=mean(r[1] for _, r in frames),
                near=mean(sum(abs(x[0]) < 60 for x in r[9]) for _, r in frames),
                ahead=mean(sum(0 < x[0] < 60 for x in r[9]) for _, r in frames),
            )
        )
    return dict(
        events=data["events"],
        traffic=len(rows[0][9]),
        last_ahead=last_ahead,
        all_behind_from_m=rows[last_ahead + 1][0]
        if last_ahead < len(rows) - 1
        else None,
        twelfths=parts,
    )


def trial(job):
    key, label, params, folder, mode, hashes = job
    cls = {"onset_only": OnsetOnly, "no_onset": NoOnset}[label]
    with patch.object(c.p.simulation, "CooperativePlanner", cls):
        assert c.p.simulation.planner_class(True) is cls
        _, score = c.audit.job((folder, "roads", key, params, mode))
    sha = score["trace_sha256"]
    assert sha == c.audit.sha(folder / (key + ".json.gz"))
    return (
        key,
        label,
        dict(
            ok=score["ok"],
            sha256=sha,
            frames=score["frames"],
            matches=[a for a, h in hashes.items() if sha == h],
        ),
    )


def analysis(source, output, mode):
    if not __debug__:
        raise RuntimeError("Assertions required")
    manifest = c.audit.read(source / "manifest.json")
    scores = c.audit.read(source / "paired.json")
    assert manifest["sources"] == c.fingerprint()
    assert scores["manifest"] == c.audit.sha(source / "manifest.json")
    assert c.draw(manifest["token"]) == manifest["inputs"]
    if mode == "run":
        output.mkdir()
        for label in ("onset_only", "no_onset"):
            (output / label).mkdir()
    jobs = []
    report = {}
    for key in ("105000", "105008"):
        entry = report[key] = {}
        hashes = {}
        for arm, root in (("P", source / "reference"), ("Q", source)):
            score = scores[arm][key]
            hashes[arm] = score["trace_sha256"]
            entry[arm] = review(root / (key + ".json.gz"), score)
        for label in ("onset_only", "no_onset"):
            jobs.append(
                (
                    key,
                    label,
                    manifest["inputs"]["roads"][key],
                    output / label,
                    mode,
                    hashes,
                )
            )
    with ProcessPoolExecutor(max_workers=4, max_tasks_per_child=1) as pool:
        for key, label, stats in pool.map(trial, jobs):
            report[key][label] = stats
            print(key, label, stats, flush=True)
    path = output / "posthoc.json"
    if mode == "run":
        c.audit.publish(path, report)
    assert c.audit.read(path) == report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("mode", choices=["run", "verify"])
    analysis(**vars(ap.parse_args()))
