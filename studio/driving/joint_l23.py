"""Compare progress and reserves over the occupied corridors, SI units."""

from typing import NamedTuple

from planner_a23 import clip, speed_limit
from planner_f23 import position


class Plan(NamedTuple):
    utility: float
    cap: float
    margin: float


def evaluate(v, cap, source, destination, crossing):
    """Half-second integration with near, merge and post-merge checkpoints.

    An actor present on both sides constrains both. Keep a follower behind
    during the overlap, even if it would pass before the last checkpoint.
    Use only measured acceleration for the first second, then coast.
    """
    x = effort = gain = 0.0
    slack = 100.0
    overlap = [*source, *destination] if crossing else destination
    for step in range(1, 13):
        t = 0.5 * step
        goal = cap
        occupied = overlap if t <= 3 else destination
        for dx, u, acc in occupied:
            if dx > 0:
                ahead, w = position(dx, u, acc, t - 0.5)
                goal = min(goal, speed_limit(v, ahead - x - 5, w))
        delta = clip(0.65 * (goal - v), -1.6, 0.8)
        x += 0.5 * (v + 0.5 * delta)
        v += delta
        effort += abs(delta)
        if step in (3, 8, 12):
            gain += x * {3: 0.2, 8: 0.3, 12: 0.5}[step]
        for dx, u, acc in occupied:
            if dx < 0 and (not crossing or t > 4):
                continue
            z, w = position(dx, u, acc, t)
            reserve = (
                z - x - 5 - 3 - 1.4 * max(0, v - w)
                if dx >= 0
                else x - z - 5 - max(3, 0.65 * w) - 1.4 * max(0, w - v)
            )
            slack = min(slack, reserve)
    return Plan(gain - 0.45 * effort - 2 * max(0, 2 - slack), cap, slack)


def choose(v, limit, source, dest, crossing=True):
    """Prefer progress, then the highest cap at equal utility, subject to feasibility."""
    plans = [
        evaluate(v, cap, source, dest, crossing)
        for cap in dict.fromkeys((limit, min(v, limit), min(limit, max(2, v - 1.2))))
    ]
    return max((p for p in plans if p.margin >= 0), default=None)
