"""Check the complete partition, including the later credit study."""

import argparse
from pathlib import Path
from sequence import partitions
from episodes import read, check_partition, sha
from rollout import sample


def verify(learning, engineering):
    lock = read(learning / "credit-lock.json")
    assert lock["inputs"] == sample(lock["token"], 117000, 24)
    manifest = read(engineering / "manifest.json")
    assert manifest["rl"] == sha(learning / "blind.json")
    assert manifest["regression"] == sha(engineering / "regression.json")
    datasets = [*partitions(learning), lock["inputs"], *manifest["inputs"].values()]
    check_partition(datasets)
    return sum(len(x) for x in datasets)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    args = argparse.ArgumentParser()
    args.add_argument("learning", type=Path)
    args.add_argument("engineering", type=Path)
    opt = args.parse_args()
    print(verify(opt.learning, opt.engineering), "inputs, no cross-partition reuse")
