"""Supplemental training. Enumerate first/second votes without branch labels."""

import argparse
from itertools import product
from pathlib import Path
from random import Random

from episodes import batch, history, read, sample, check_partition
from tools.studio_r.scenarios import BRANCHES


def spaced():
    """Balance one preassigned continuation per road, before any simulations."""
    full = sample("sequence-support-v1", 116000, 64)
    labels = list(BRANCHES) * 16
    Random("balanced-116").shuffle(labels)
    keys = [f"{116000 + i}-{label}" for i, label in enumerate(labels)]
    return {key: full[key] for key in keys}


def grid():
    """The third vote, if any, uses the original guarded baseline."""
    states = list(product(range(2), repeat=3))
    return {
        ("q" if a == b == 1 else f"grid-{a}{b}"): {
            "".join(map(str, s)) + str(t): move
            for s in states
            for t, move in enumerate((a, b))
        }
        for a, b in product(range(3), repeat=2)
    }


def partitions(r):
    return [
        *history(),
        sample("train-v1", 110000, 40),
        sample("dev-v1", 111000, 10),
        read(r / "blind.json")["input"],
        spaced(),
    ]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    check_partition(partitions(args.root))
    batch(args.root / "grid", spaced(), grid(), True, args.workers)
