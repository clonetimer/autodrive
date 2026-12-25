"""Closed-loop scoring uses measured state only, independently of planning."""

from math import hypot
from statistics import mean
from score_e23 import comfort


def stopping(rows):
    spans = []
    begin = None
    for i in range(len(rows) + 1):
        if i < len(rows) and rows[i][1] < 0.2:
            if begin is None:
                begin = i
        elif begin is not None:
            if i - begin >= 6:
                launch = next(
                    (k for k in range(i, len(rows)) if rows[k][1] > 1.2), None
                )
                spans.append([begin, i - 1, launch])
            begin = None
    return spans


def measure(d):
    p, route, rows = d["params"], d["route"], d["rows"]
    m = comfort([q[:4] + [q[12]] + q[5:7] for q in rows])
    peak = max(abs(r[3] - r[6]) for r in rows)
    stops = stopping(rows)
    changes = [e for e in d["events"] if e[1] == "complete"]
    cuts = []
    near = []
    rear = gap = ttc = None
    n = len(p["traffic"])
    for i, r in enumerate(rows):
        close = 0
        for j, (ds, off, u, x, y, h) in enumerate(r[9]):
            close += abs(ds) < 60
            if (
                i
                and 0 < ds < 55
                and abs(r[3] + 3.5) < 1.3
                and abs(off + 3.5) <= 1.75 < abs(rows[i - 1][9][j][1] + 3.5)
            ):
                if not any(e[1] == j for e in cuts):
                    cuts.append([i, j, ds])
            if abs(off - r[3]) >= 2.2:
                continue
            g = hypot(x - r[10], y - r[11]) - 5
            gap = g if gap is None else min(g, gap)
            if ds < 0:
                rear = g if rear is None else min(g, rear)
            elif r[1] - u > 0.5:
                z = max(g, 0) / (r[1] - u)
                ttc = z if ttc is None else min(ttc, z)
        near.append(close)
    ok = dict(
        clean=not d["bad"],
        traffic=not d["npc"]
        and all(len(r[9]) == n for r in rows)
        and any(d["responses"]),
        route=rows[-1][0] >= route["finish"]
        and all(any(a <= r[0] < b for r in rows) for a, b, k in route["geometry"] if k),
        tracking=peak <= 0.53 and m["rms"] <= 0.22,
        gap=gap is not None and gap >= 1,
        settled=all(
            abs(r[3] + 3.5 * r[8]) < 0.30 and abs(r[4]) < 0.06 for r in rows[-12:]
        )
        and sum(e[1] == "start" for e in d["events"])
        == sum(e[1] in ("complete", "recovered") for e in d["events"]),
        comfort=m["peak_lateral"] <= 4.5 and m["steer_step"] <= 0.110001,
    )
    goal = route["goal_lane"]
    margin = None
    if goal is not None:
        arrivals = [e[0] for e in changes if e[3] == goal]
        if arrivals:
            margin = route["goal_s"] - rows[arrivals[-1]][0]
        ok["navigation"] = (
            margin is not None
            and margin >= 0
            and all(
                abs(r[3] + 3.5 * goal) < 0.35 for r in rows if r[0] >= route["goal_s"]
            )
        )
    if p["family"] in ("weave", "contest", "mixed"):
        ok["cutins"] = len(cuts) >= 2
    if p["family"] == "contest":
        ok["contest"] = len(cuts) >= 2 and cuts[1][0] - cuts[0][0] <= 16
    if p["family"] == "navigate":
        ok["passing"] = bool(changes and any(r[9][0][0] < -7 for r in rows))
    release = []
    braking = []
    for start, end in p["stops"]:
        j = 1 if p["family"] == "mixed" else 0
        ahead = rows[start:end]
        braking.append(
            any(
                0 < r[9][j][0] < 45 and abs(r[9][j][1] - r[3]) < 2.2 and r[2] < -0.04
                for r in ahead
            )
            and any(r[9][j][2] < 0.2 for r in ahead)
        )
        pair = next((t for t in stops if start <= t[0] < end and t[1] >= end - 3), None)
        release.append(
            None if pair is None or pair[2] is None else (pair[2] - end) / 10
        )
    if release:
        ok["brake"] = all(braking)
        ok["cycles"] = all(t is not None for t in release)
        ok["launch"] = all(t is not None and 0 <= t <= 4.0 for t in release)
    return dict(
        m,
        ok=all(ok.values()),
        checks=ok,
        frames=len(rows),
        cutins=cuts,
        stops=stops,
        launch_s=release,
        changes=len(changes),
        gap_m=gap,
        rear_gap_m=rear,
        ttc_s=ttc,
        peak_error_m=peak,
        margin_m=margin,
        near_mean=mean(near),
        near_initial=near[0],
        distance_m=rows[-1][0],
        max_brake_step=max((a[2] - b[2] for a, b in zip(rows, rows[1:])), default=0.0),
        low_mps=min(r[1] for r in rows),
    )
