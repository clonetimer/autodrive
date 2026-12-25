"""Random 5–10 km continuous traffic under the six F tasks.

A measured route never exceeds the native 2048 m map square. Each return
turn consists of three same-sign arcs joined by short tangents. Paired
shallow bends in each long leg cancel both yaw and transverse displacement.
"""

import random
from math import ceil, pi, radians

from cases_f23 import FAMILIES
from cases_f23 import sample as incident


def sample(r, j, km=None):
    """Select an initial incident, a return course, and reactive driver styles."""
    if km is None:
        km = r.uniform(5.01, 9.99)
    if not 5 <= km <= 10:
        raise ValueError("Distance must be between 5 and 10 km")
    p = incident(r, j, True)
    length = 1000 * km
    legs = ceil((length + 150) / 1550)
    radius = r.uniform(89, 103)
    short = r.uniform(15, 21)
    side = r.choice((-1, 1))
    straight = r.uniform(110, 135)
    approach = 160
    # Exactly legs-1 return bends, each with a following level section.
    turn_cost = (legs - 1) * (pi * radius + 2 * short + straight * 2)
    middle = (length - turn_cost - 55 - approach) / legs
    arcs = []
    for i in range(legs):
        a = r.uniform(13.0, 19.0)
        b = r.uniform(140, 178)
        run = (middle - 4 * radians(a) * b) / 3
        if run < 50:
            raise ValueError("Straight too short")
        bend = side * r.choice((-1, 1))
        arcs.extend([[b * sign, a, run] for sign in (bend, -bend, -bend)])
        arcs.append([b * bend, a, straight])
        if i < legs - 1:
            sign = side * (-1) ** i
            arcs.extend([[radius * sign, 60, t] for t in (short, short, straight)])
    pitch = 2 * radius + 2 * short * 3**0.5 / 2
    for actor in p["traffic"]:
        actor["pace"] = r.uniform(9.15, 10.5)
        actor["patience"] = r.randint(25, 75)
        actor["offset"] = r.randint(0, 420)
        actor["period"] = r.randint(475, 670)
        actor["slow"] = r.uniform(6.6, 8.3)
    p.update(
        arcs=arcs,
        approach=approach,
        expected_m=length,
        steps=ceil(length / 0.62 + 800),
        start_position=[-835, -side * pitch * (legs - 1) / 2],
        lagged=bool((j // len(FAMILIES) + j) % 2),
    )
    return p


def develop():
    r = random.Random(230707)
    return {81000 + j: sample(r, j, 5.02 + j * 0.02) for j in range(3)}


def build(token, count=6):
    r = random.Random(token)
    return {
        "token": token,
        "cases": {str(82000 + j): sample(r, j) for j in range(count)},
    }
