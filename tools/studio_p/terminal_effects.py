"""Count changed physical trajectories separately from blocked starts on short roads."""

import argparse
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_p import campaign as c
from maneuver import runout
from tools.studio_p.encounters import ACTOR, KEY, variants


def facts(data):
    assert data["route"]["goal_lane"] is None and not data["route"]["zones"]
    starts = []
    for i, kind, *_ in data["events"]:
        if kind != "start":
            continue
        row = data["rows"][i]
        remaining = data["route"]["finish"] - row[0]
        starts.append(dict(frame=i, remaining_m=remaining, limit_m=runout(row[1])))
    return dict(
        starts=starts,
        completed=sum(e[1] == "complete" for e in data["events"]),
        frames=len(data["rows"]),
    )


def compare(pair):
    old, new = pair["O"], pair["P"]
    kept = {s["frame"] for s in new["starts"]}
    blocked = [
        s
        for s in old["starts"]
        if s["remaining_m"] < s["limit_m"] and s["frame"] not in kept
    ]
    return dict(
        changed=old["sha256"] != new["sha256"],
        blocked=blocked,
        recovered=not old["ok"] and new["ok"] and bool(blocked),
        possible_cost=old["ok"]
        and old["completed"] > new["completed"]
        and bool(blocked),
        delta_frames=new["frames"] - old["frames"],
        **pair,
    )


def tally(items):
    return dict(
        routes=len(items),
        changed=[name for name, v in items.items() if v["changed"]],
        blocked_routes=[name for name, v in items.items() if v["blocked"]],
        recovered=[name for name, v in items.items() if v["recovered"]],
        possible_cost=[name for name, v in items.items() if v["possible_cost"]],
        pairs=items,
    )


def extract(path, expected):
    assert c.audit.sha(path) == expected.get("trace_sha256", expected.get("sha256"))
    with gzip.open(path) as f:
        data = json.load(f)
    result = facts(data)
    result.update(sha256=c.audit.sha(path), ok=expected["ok"])
    assert expected["frames"] == result["frames"]
    return result


def response(path, onset, digest):
    """First 8 s from the scheduled stimulus, including non-crossings."""
    assert c.audit.sha(path) == digest
    with gzip.open(path) as stream:
        rows = json.load(stream)["rows"][onset : onset + 80]
    return {
        "samples": len(rows),
        "start_speed": rows[0][1] if rows else None,
        "min_speed": min((r[1] for r in rows), default=None),
        "min_actor_speed": min((r[9][ACTOR][2] for r in rows), default=None),
        "braking_samples": sum(r[2] < -0.04 for r in rows),
    }


def report(root, baseline, probes, encounters):
    reg = c.audit.read(root / "regression.json")
    assert reg["sources"] == c.fingerprint()
    old = c.audit.read(c.DOC / "cutins.json")
    extra = c.audit.read(c.DOC / "terminal-paired.json")
    out = {}
    for group in ("fixed", "blind"):
        items = {}
        if group == "blind":
            data = c.audit.read(root / "paired.json")
            assert data["manifest"] == c.audit.sha(root / "manifest.json")
            keys = c.audit.read(root / "manifest.json")["inputs"]["cutins"]
        else:
            keys = reg["inputs"]["cutins"]
        for key in keys:
            rel = Path("cutins") / (key + ".json.gz")
            if group == "fixed":
                folder = baseline / (
                    "round_o23" if key in old else "terminal_o23/reference"
                )
                before = old[key] if key in old else extra[key]["j"]
                after = reg["results"][key]
            else:
                folder = root / "reference"
                before, after = data["O"][key], data["P"][key]
            items[key] = compare(
                {"O": extract(folder / rel, before), "P": extract(root / rel, after)}
            )
        out[group] = tally(items)
    for label, folder, filename in (
        ("probes", probes, "terminal-probes.json"),
        ("encounters", encounters, "encounters.json"),
    ):
        out[label] = tally(
            {
                name: compare(
                    {
                        arm: extract(
                            folder / (name + "-" + arm) / "cutins/101007.json.gz", spec
                        )
                        for arm, spec in pair.items()
                    }
                )
                for name, pair in c.audit.read(folder / filename).items()
            }
        )
    results = out["encounters"]["pairs"]
    controls = out["fixed"]["pairs"][KEY]
    windows = out["response_windows"] = {}
    for name, onset, _ in variants():
        for arm in ("O", "P"):
            baseline_dir = baseline / "round_o23" if arm == "O" else root
            rel = Path("cutins") / (KEY + ".json.gz")
            windows.setdefault(str(onset) + "-unchanged", {})[arm] = response(
                baseline_dir / rel, onset, controls[arm]["sha256"]
            )
            windows.setdefault(name, {})[arm] = response(
                encounters / (name + "-" + arm) / rel,
                onset,
                results[name][arm]["sha256"],
            )
    return out


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    for arg in ("root", "baseline", "probes", "encounters"):
        ap.add_argument(arg, type=Path)
    print(json.dumps(report(**vars(ap.parse_args())), allow_nan=False, indent=2))
