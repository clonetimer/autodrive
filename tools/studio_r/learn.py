"""Batch tabular Q-learning over event-to-event transitions of real rollouts.

Use the matched Q drive as an action-independent baseline for the reward.
Episodes end at 12 s. The first action is chosen without the continuation label.
"""

import argparse
import gzip
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean
from episodes import NAMES, conditions, read, put, sha
from rollout import key
from tools.studio_r.scenarios import sample
from release_r23 import NORMAL

GAMMA = 0.995
ROADS = 3
MIN_ADVANTAGE = 0.04


def rewards(d):
    """One reward per applied control; punish loss of clearance and harsh motion."""
    rows = d["rows"]
    result = []
    for i, row in enumerate(rows):
        nxt = rows[min(i + 1, len(rows) - 1)]
        progress = nxt[0] - row[0]
        braking = max(0, -row[2])
        jerk = (
            abs(nxt[1] - 2 * row[1] + rows[i - 1][1]) * 100
            if 0 < i < len(rows) - 1
            else 0.0
        )
        risk = 0.0
        for dx, y, v, xw, yw, _ in nxt[9]:
            if abs(y - nxt[3]) < 2.2:
                gap = math.hypot(xw - nxt[10], yw - nxt[11]) - 5
                closing = (nxt[1] - v) if dx >= 0 else (v - nxt[1])
                risk = max(
                    risk, max(0.0, 4.0 - gap) ** 2 + max(0.0, 1.5 * closing - gap) ** 2
                )
        result.append(
            0.5 * progress
            - 0.12 * braking
            - 0.012 * jerk
            - 0.035 * max(0.0, jerk - 5.0)
            - 0.20 * risk
        )
    m = d["metrics"]
    if (
        d["bad"]
        or d["npc"]
        or m["gap_m"] is None
        or m["gap_m"] < 2
        or not m["checks"]["continuity"]
    ):
        result[-1] -= 500.0
    return result


def load_trace(folder, k, arm, rec, params):
    path = folder / arm / (k + ".json.gz")
    assert sha(path) == rec["sha"]
    with gzip.open(path) as f:
        d = json.load(f)
    assert d["seed"] == int(k.split("-")[0]) and d["params"] == params
    assert len(d["rows"]) == rec["frames"]
    for tick, state, a, old, base, actual in rec["votes"]:
        assert actual == d["rows"][tick][2] and old == d["rows"][tick - 1][2]
    return d


def transitions(road, events, rs, base):
    for i, event in enumerate(events):
        begin, state, action = event[:3]
        last = i == len(events) - 1
        end = len(rs) if last else events[i + 1][0]
        assert begin < end
        # Subtract only observed, aligned portions. Terminal penalty is retained.
        r = sum(
            GAMMA ** (j - begin) * (rs[j] - (base[j] if j < len(base) else 0))
            for j in range(begin, end)
        )
        yield (
            road,
            key(state),
            action,
            r,
            GAMMA ** (end - begin),
            None if last else key(events[i + 1][1]),
        )


def fit(rows):
    groups = defaultdict(lambda: defaultdict(list))
    for road, state, a, r, g, nxt in rows:
        groups[state, a][road].append((r, g, nxt))

    def eligible(s, a):
        return len(groups.get((s, a), {})) >= ROADS

    states = sorted({s for s, a in groups})
    q = {sa: 0.0 for sa in groups}

    def best(s):
        if s is None:
            return 0.0
        return max((q[s, a] for a in range(3) if eligible(s, a)), default=0.0)

    changes = []
    for _ in range(32):
        new = {
            sa: mean(
                mean(r + g * best(nxt) for r, g, nxt in events)
                for events in by_road.values()
            )
            for sa, by_road in groups.items()
        }
        residual = max((abs(new[sa] - q[sa]) for sa in q), default=0.0)
        q = new
        changes.append(residual)
        if residual < 1e-8:
            break
    policy = {}
    report = {}
    for s in states:
        supported = [a for a in range(3) if eligible(s, a)]
        a = NORMAL
        if NORMAL in supported:
            winner = max(supported, key=lambda x: q[s, x])
            if q[s, winner] > q[s, NORMAL] + MIN_ADVANTAGE:
                a = winner
        policy[s] = a
        report[s] = dict(
            values=[q.get((s, b)) for b in range(3)],
            roads=[len(groups.get((s, b), {})) for b in range(3)],
        )
    return policy, report, changes


def train(root):
    folder = root / "train"
    params = read(folder / "inputs.json")
    assert params == sample("train-v1", 110000, 40)
    assert read(folder / "sources.json") == conditions()
    results = read(folder / "results.json")
    assert set(results) == set(params)
    rows = []
    counters = defaultdict(int)
    roads = set()
    for k, p in params.items():
        assert set(results[k]) == set(NAMES)
        fs = {}
        for arm, rec in results[k].items():
            d = load_trace(folder, k, arm, rec, dict(p, steps=120))
            assert len(d["rows"]) == 120 or d["bad"]
            fs[arm] = rewards(d)
            counters["episodes"] += 1
            counters["frames"] += len(d["rows"])
            counters["unsafe"] += int(
                bool(d["bad"] or d["npc"] or (rec["gap"] or 0) < 2)
            )
        for arm, rec in results[k].items():
            v = rec["votes"]
            road = k.split("-")[0]
            if v:
                roads.add(road)
                counters["active"] += 1
                counters["multi"] += int(len(v) > 1)
            rows.extend(transitions(road, v, fs[arm], fs["q"]))
    policy, report, updates = fit(rows)
    return dict(
        policy=policy,
        values=report,
        residual=updates,
        counts=dict(counters),
        roads=len(roads),
        transitions=len(rows),
        bootstrap=sum(x[-1] is not None for x in rows),
        gamma=GAMMA,
        min_roads=ROADS,
        min_advantage=MIN_ADVANTAGE,
        sources=conditions(),
        train=sha(folder / "results.json"),
        learner=sha(Path(__file__)),
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    model = train(args.root)
    if args.verify:
        assert model == read(args.root / "policy.json")
    else:
        put(args.root / "policy.json", model)
    print({k: v for k, v in model.items() if k not in ("sources", "values")})
