"""A whole road, including its four continuations, belongs to one partition."""

from copy import deepcopy
from random import Random
import cases_f23

BRANCHES = ("withdraw", "enter", "pause", "stop")


def sample(token, start, size):
    r = Random("R1-roads/" + str(token))
    out = {}
    for i in range(size):
        scene = cases_f23.sample(r, 1, False)
        scene["family"] = "single_approach"
        scene["lagged"] = bool(i % 2)
        lane = 2 * ((i // 2 + i) % 2)
        scene["traffic"][0].update(lane=2 - lane, moves=[])
        v = scene["ego_v"]
        tick = r.randint(10, 16)
        duration = r.randint(18, 23)
        edge = lane + (1 - lane) * r.uniform(0.29, 0.343)
        middle = tick + duration
        slow = v - r.uniform(1.4, 2.45)
        scene["traffic"][1].update(
            lane=lane,
            dx=r.uniform(10.65, 14.9),
            v=v + r.uniform(0.05, 0.45),
            speeds=[[tick + 9, slow]],
            moves=[[tick, edge, duration]],
        )
        end = r.uniform(8.5, 9.2)
        for b in BRANCHES:
            p = deepcopy(scene)
            car = p["traffic"][1]
            car["moves"].append(
                [
                    middle + (7 if b == "pause" else 0),
                    lane if b == "withdraw" else 1,
                    24,
                ]
            )
            if b == "stop":
                car["speeds"] += [[middle + 20, 0], [middle + 65, end]]
            else:
                car["speeds"].append([middle + 12, end])
            out[str(start + i) + "-" + b] = p
    return out
