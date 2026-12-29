"""Offline final-third traffic comparisons. Does not launch the simulator.

Run at the workspace root with:
  python -B autodrive/tools/studio_r/front.py fixed --out rtraffic/fixed-front.json
  python -B autodrive/tools/studio_r/front.py blind --out rtraffic/blind-front.json

Pass one or more road IDs after "fixed" for a subset. Unfinished fixed runs
skip unopened / partially written R archives and list the missing IDs. Blind
evaluation requires the full sealed set and its matching paired.json.
"""

import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path
from statistics import mean

BASE = Path.cwd()
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
import interaction_metrics as interaction

RANGE = interaction.RANGE
HZ = 10
COUNTS = (
    "final_frames",
    "front_frames",
    "near_vehicle_frames",
    "front_vehicle_frames",
    "front_appearances",
    "from_behind",
    "from_far",
    "moves",
    "moves_ahead",
    "front_entries",
    "nearby_brake_events",
    "ego_starts",
    "ego_completions",
    "ego_aborts",
)


def ensure(test, context):
    if not test:
        raise ValueError(context)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, expected=None):
    raw = path.read_bytes()
    if expected is not None:
        ensure(digest(raw) == expected, f"Manifest mismatch at {path}")
    return json.loads(raw)


def population(scope):
    """Restrict the fixed analysis to disclosed roads, even during a new draw."""
    old, new = BASE / "round_q23", BASE / "round_r23"
    if scope == "blind":
        marker = new / "paired.json"
        if not marker.is_file():
            raise SystemExit("Blind inspection is locked until paired.json exists.")
        paired = read(marker)
        manifest = read(new / "manifest.json", paired["manifest"])
        return (
            manifest["inputs"]["roads"],
            new / "reference",
            new,
            paired["Q"],
            paired["R"],
        )
    known = read(old / "regression.json")
    published = read(old / "paired.json")
    prior = read(old / "manifest.json", published["manifest"])
    roads = known["inputs"]["roads"] | prior["inputs"]["roads"]
    ensure(len(roads) == 74, "Expected exactly the disclosed 74 Q long roads")
    registry = new / "regression.json"
    scores = None
    if registry.is_file():
        reg = read(registry)
        ensure(reg["inputs"]["roads"] == roads, "R and Q fixed inputs differ")
        scores = reg["results"]
    return roads, old, new, known["results"] | published["Q"], scores


def rates(d):
    n = d["final_frames"]
    return {
        "near": d["near_vehicle_frames"] / n if n else None,
        "front_per_tick": d["front_vehicle_frames"] / n if n else None,
        "front_present_fraction": d["front_frames"] / n if n else None,
    }


def measure(raw, key, params, sha):
    data = json.loads(gzip.decompress(raw))
    ensure(
        data["seed"] == int(key) and data["params"] == params, f"{key} input mismatch"
    )
    rows = data["rows"]
    finish = data["route"]["finish"]
    ensure(abs(finish - params["expected_m"]) < 0.02, f"{key} road mismatch")
    ensure(
        len(rows) == len(data["predictions"]) <= params["steps"], f"{key} frame count"
    )
    ensure(len(rows[0][9]) == len(params["traffic"]), f"{key} vehicle roster")
    ensure(
        data["bad"] or len(rows) == params["steps"] or rows[-1][0] >= finish,
        f"{key} unexpectedly truncated",
    )
    report = interaction.summarize(data)
    final = report["thirds"][2]
    n = front_frames = nearby = ahead = rear = far = run = longest = 0
    best = None
    actors = set()
    for i, row in enumerate(rows):
        if row[0] < 2 * finish / 3:
            run = 0
            continue
        n += 1
        present = False
        for j, car in enumerate(row[9]):
            x = car[0]
            nearby += abs(x) < RANGE
            if 0 < x < RANGE:
                actors.add(j)
                ahead += 1
                present = True
                # No credit for vehicles already ahead at the segment boundary.
                if i and rows[i - 1][0] >= 2 * finish / 3:
                    previous = rows[i - 1][9][j][0]
                    rear += previous <= 0
                    far += previous >= RANGE
        front_frames += present
        run = 0 if present else run + 1
        if run > longest:
            longest, best = run, [i + 1 - run, i]
    ensure(n == final["frames"], f"{key} third boundary mismatch")
    ego = [e[1] for e in data["events"] if rows[e[0]][0] >= 2 * finish / 3]
    out = dict(
        sha256=sha,
        route_finished=rows[-1][0] >= finish,
        final_frames=n,
        front_frames=front_frames,
        front_vehicle_frames=ahead,
        near_vehicle_frames=nearby,
        front_actors=sorted(actors),
        longest_no_front_frames=longest if n else None,
        longest_no_front_s=longest / HZ if n else None,
        longest_no_front_interval=best,
        front_appearances=rear + far,
        from_behind=rear,
        from_far=far,
        moves=final["moves"],
        moves_ahead=sum(e["third"] == 2 and e["ds"] > 0 for e in report["events"]),
        front_entries=final["front_entries"],
        nearby_brake_events=final["braking"],
        ego_starts=ego.count("start"),
        ego_completions=ego.count("complete"),
        ego_aborts=ego.count("abort"),
    )
    out.update(rates(out))
    ensure(not n or out["near"] == final["near_mean"], f"{key} density mismatch")
    return out


def load_pair(key, params, old, new, baseline, candidate):
    # Hash the bytes that were actually decoded. When the two arms are identical
    # only parse once. Never retain a second road's frame matrix in memory.
    new_raw = (new / (key + ".json.gz")).read_bytes()
    new_sha = digest(new_raw)
    if candidate is not None:
        ensure(new_sha == candidate[key]["trace_sha256"], f"{key} R hash mismatch")
    r = measure(new_raw, key, params, new_sha)
    del new_raw
    old_raw = (old / (key + ".json.gz")).read_bytes()
    old_sha = digest(old_raw)
    ensure(old_sha == baseline[key]["trace_sha256"], f"{key} Q hash mismatch")
    q = r if new_sha == old_sha else measure(old_raw, key, params, old_sha)
    for arm, m, registry in (("Q", q, baseline), ("R", r, candidate)):
        if registry is None:
            continue
        scored = registry[key]["interaction_metrics"]["thirds"][2]
        ensure(
            all(m[k] == scored[k] for k in ("moves", "front_entries"))
            and (not m["final_frames"] or m["near"] == scored["near_mean"]),
            f"{key} {arm} disagreement with interaction scoring",
        )
    return {"Q": q, "R": r}


def totals(pairs, arm):
    rows = {key: pair[arm] for key, pair in pairs.items()}
    obs = {k: d for k, d in rows.items() if d["final_frames"]}
    out = {field: sum(row[field] for row in rows.values()) for field in COUNTS}
    out.update(rates(out))
    out.update(
        routes=len(rows),
        with_final=len(obs),
        finished=sum(r["route_finished"] for r in rows.values()),
        routes_without_front=sum(r["front_frames"] == 0 for r in obs.values()),
        routes_with_front_entry=sum(r["front_entries"] > 0 for r in obs.values()),
        routes_with_moves=sum(r["moves"] > 0 for r in obs.values()),
    )
    out["equal_route_means"] = {
        field: mean(row[field] for row in obs.values()) if obs else None
        for field in (
            "near",
            "front_per_tick",
            "front_present_fraction",
            "longest_no_front_s",
            "moves",
            "front_entries",
        )
    }
    worst = max(obs, key=lambda k: obs[k]["longest_no_front_frames"], default=None)
    out["longest_no_front_s"] = obs[worst]["longest_no_front_s"] if worst else None
    out["longest_no_front_route"] = (
        worst if worst and out["longest_no_front_s"] else None
    )
    return out


def compare(scope, keys):
    roads, old, new, baseline, candidate = population(scope)
    if scope == "blind" and keys:
        raise SystemExit("Blind reports include all sealed roads.")
    selected = sorted(set(keys or roads), key=int)
    ensure(
        set(selected) <= set(roads),
        "IDs must belong to the selected long-road population",
    )
    pairs, pending = {}, []
    for key in selected:
        path = new / (key + ".json.gz")
        if candidate is None and (not path.is_file() or path.stat().st_size == 0):
            pending.append(key)
            continue
        try:
            pairs[key] = load_pair(key, roads[key], old, new, baseline, candidate)
        except EOFError:
            if candidate is not None:
                raise
            pending.append(key)
    return dict(
        scope=scope,
        requested=len(selected),
        expected=len(roads),
        pending=pending,
        scores_archived=candidate is not None,
        full_cohort=len(pairs) == len(roads) and candidate is not None,
        definitions=dict(
            segment="Final third by ego road station. 10 Hz. All lanes.",
            near="Absolute longitudinal centre distance <60 m.",
            front="0 < relative road station <60 m. Rates pool frames. Separate route averages.",
            front_appearances="Transitions into the forward band from behind or beyond 60 m; repeated visits count.",
            moves="Measured nearby settled lane changes using interaction_metrics.summarize.",
            moves_ahead="Settled moves with a positive relative station at the crossing.",
            front_entries="Subset of settled moves entering ego lane ahead of centred ego.",
            longest_no_front_interval="Inclusive global frame indices, first longest empty interval.",
        ),
        totals={a: totals(pairs, a) for a in ("Q", "R")},
        pairs=pairs,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("fixed", "blind"))
    parser.add_argument("ids", nargs="*")
    parser.add_argument("--out", type=Path)
    opts = parser.parse_args()
    report = compare(opts.scope, opts.ids)
    rendered = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if opts.out:
        opts.out.write_text(rendered, encoding="utf-8")
        print(f"{len(report['pairs'])}/{report['expected']} long roads -> {opts.out}")
    else:
        sys.stdout.write(rendered)
