"""Continuous route sampling with heterogeneous drivers and variable density."""

from random import Random

import cases_g23
from cases_f23 import FAMILIES


def sample(r, j, km=None, extra=None):
    p = cases_g23.sample(r, j, km)
    # Add vehicles ahead on the first bend at t=0 only. A minimum 30 m
    # longitudinal headway remains to any vehicle from the original opening.
    count = r.randrange(4) if extra is None else extra
    for lane in r.sample(range(3), count):
        p["traffic"].append(
            {
                "lane": lane,
                "dx": r.uniform(176, 193),
                "v": r.uniform(8.5, 10.1),
                "pace": r.uniform(8.8, 10.8),
                "patience": r.randint(24, 80),
                "offset": r.randrange(550),
                "period": r.randint(445, 705),
                "slow": r.uniform(6.7, 8.1),
                "moves": [],
                "speeds": [],
            }
        )
    return p


def develop():
    r = Random(230801)
    return {
        83000 + j: sample(r, j, km, extra=extra)
        for j, km, extra in [(3, 5, 3), (9, 7.5, 1), (5, 5, 2), (4, 10, 3)]
    }


def draw(token):
    """Two distance bands per task, opposite sensing modes, extra queue cases."""
    r = Random(token)
    cases = {}
    for j in range(2 * len(FAMILIES)):
        band = j // len(FAMILIES)
        km = r.uniform(5 + band * 2.5, 7.5 + band * 2.5)
        cases[str(84000 + j)] = sample(r, j, km)
    for j in range(2):
        cases[str(84012 + j)] = sample(r, 3 + 6 * j)
    return cases
