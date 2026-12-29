"""Independent 10 Hz traffic diagnostics from measured positions and pedals.

Vehicles keep their observation index for the full run. Distances are signed
road station differences, as in G. Neither scripts nor planner flags determine
which manoeuvres count. All frame, actor, lane and third indices start at zero.
"""

from statistics import mean

WIDTH = 3.5
RANGE = 60.0
STABLE = 6
WINDOW = 40


def _third(s, finish):
    return max(0, min(2, int(3 * s / finish)))


def _braking(rows, cross, actor, lane):
    """New sustained braking near a forward entry, not a causal attribution.

    Require three non-braking samples then three braking samples. The actor
    must still be ahead and nearby, and ego centred in the receiving lane.
    """
    for k in range(max(3, cross - 10), min(len(rows) - 2, cross + 16)):
        if (
            0 < rows[k][9][actor][0] <= RANGE
            and abs(rows[k][3] + lane * WIDTH) < 0.7
            and all(r[2] >= -0.04 for r in rows[k - 3 : k])
            and all(r[2] < -0.04 for r in rows[k : k + 3])
        ):
            return k
    return None


def _moves(rows, actor, n, finish):
    # Record a transition between two runs at adjacent centres only once.
    # The final crossing fixes the timestamp even when the boundary chatters.
    stable = None
    previous = None
    run = 0
    last_center = cross = -1
    for i, r in enumerate(rows):
        offset = r[9][actor][1]
        lane = round(-offset / WIDTH)
        if lane != previous:
            cross = i
            previous = lane
            run = 0
        if not 0 <= lane < n or abs(offset + WIDTH * lane) >= 0.35:
            run = 0
            continue
        run += 1
        if run < STABLE:
            continue
        source, start = stable, last_center
        stable, last_center = lane, i
        if source is None or abs(lane - source) != 1:
            continue
        if not (start < cross <= start + WINDOW and i < cross + WINDOW):
            continue
        # Reject jumps and distant changes even if the vehicle later gets close.
        if any(
            abs(rows[k][9][actor][1] - rows[k - 1][9][actor][1]) > 0.6 + 1e-9
            for k in range(start + 1, i + 1)
        ):
            continue
        ds = rows[cross][9][actor][0]
        if max(abs(ds), abs(r[9][actor][0])) > RANGE:
            continue
        s = rows[cross][0]
        ego = round(-rows[cross][3] / WIDTH)
        centred = all(
            abs(q[3] + ego * WIDTH) < 0.7 for q in rows[cross - 5 : cross + 6]
        )
        into = centred and ego == lane
        brake = _braking(rows, cross, actor, lane) if into and ds > 0 else None
        yield {
            "frame": cross,
            "settled_frame": i,
            "s": s,
            "third": _third(s, finish),
            "actor": actor,
            "source": source,
            "target": lane,
            "ds": ds,
            "into_ego": into,
            "out_of_ego": centred and ego == source,
            "brake_frame": brake,
        }


def summarize(data):
    """Measure local density, settled moves and distinct actors by route third.

    near_mean averages per-frame counts within 60 m by road station.
    late_* pools the last two thirds and excludes the initial 85 seconds.
    """
    rows = data["rows"]
    finish = data["route"]["finish"]
    if not rows or finish <= 0:
        raise ValueError("Expected a nonempty log and positive route length")
    count = len(rows[0][9])
    density = [[], [], []]
    for row in rows:
        if len(row[9]) != count:
            raise ValueError("Vehicle roster changed within the drive")
        density[_third(row[0], finish)].append(sum(abs(c[0]) < RANGE for c in row[9]))
    events = sorted(
        (
            event
            for j in range(count)
            for event in _moves(rows, j, data["route"]["n"], finish)
        ),
        key=lambda e: (e["frame"], e["actor"]),
    )
    thirds = []
    for k, counts in enumerate(density):
        group = [e for e in events if e["third"] == k]
        thirds.append(
            {
                "frames": len(counts),
                "near_mean": mean(counts) if counts else 0,
                "moves": len(group),
                "actors": len({e["actor"] for e in group}),
                "into_ego": sum(e["into_ego"] for e in group),
                "out_of_ego": sum(e["out_of_ego"] for e in group),
                "front_entries": sum(e["into_ego"] and e["ds"] > 0 for e in group),
                "braking": sum(e["brake_frame"] is not None for e in group),
            }
        )
    late = [e for e in events if e["frame"] >= 850 and e["s"] > finish / 3]
    return {
        "thirds": thirds,
        "events": events,
        "actors": len({e["actor"] for e in events}),
        "late_moves": len(late),
        "late_actors": len({e["actor"] for e in late}),
    }


def coverage(inter):
    """Scenario coverage is distinct from driving performance."""
    later = inter["thirds"][1:]
    return {
        "sustained_density": all(x["near_mean"] >= 4 for x in later),
        "middle_move": later[0]["moves"] >= 1,
        "final_move": later[1]["moves"] >= 1,
        "distinct_drivers": inter["late_actors"] >= 2,
    }
