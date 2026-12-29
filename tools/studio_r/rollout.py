"""MetaDrive physics episodes and traces, with explicit action logging."""

import gzip
import hashlib
import json
import sys
from pathlib import Path
from random import Random
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
import simulation
from planner_q23 import ShortPlanner
from release_r23 import Release, NORMAL
from tools.studio_q import approach
from tools.studio_r.scenarios import sample


def key(state):
    return "".join(map(str, state))


def action(table, state):
    return table.get(key(state), NORMAL)


def run(params, seed, model):
    instances = []
    rng = Random("R1-explore/" + str(seed))

    class Trial(Release, ShortPlanner):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            instances.append(self)

        def choose(self, state):
            if isinstance(model, int):
                return model
            if model == "mix":
                return rng.randrange(3)
            return action(model, state)

    with patch.object(simulation, "ShortPlanner", Trial):
        data = simulation.drive(seed, params)
    assert len(instances) == 1
    return data, instances[0].release_log


def save(path, data):
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    b = gzip.compress(raw, compresslevel=1, mtime=0)
    with path.open("xb") as h:
        h.write(b)
    return hashlib.sha256(b).hexdigest()


def job(spec):
    folder, k, params, arm, model, prefix = spec
    seed = int(k.split("-")[0])
    if prefix:
        params = dict(params, steps=120)
    data, votes = run(params, seed, model)
    sha = save(folder / arm / (k + ".json.gz"), data)
    m = data["metrics"]
    return (
        k,
        arm,
        dict(
            sha=sha,
            votes=votes,
            frames=len(data["rows"]),
            gap=m["gap_m"],
            bad=data["bad"],
            npc=data["npc"],
            response=approach.observe(data),
            ok=m["ok"],
            checks=m["checks"],
        ),
    )


if __name__ == "__main__":
    import time

    t = time.time()
    for k, p in list(sample("pilot", 109000, 6).items())[::4]:
        d, v = run(dict(p, steps=120), int(k.split("-")[0]), 2)
        print(
            round(time.time() - t, 2),
            k,
            len(d["rows"]),
            [(r[0], r[1], round(r[5] - r[4], 3)) for r in v],
            flush=True,
        )
