"""Paired approaches, each with three possible continuations at the lane edge."""

from copy import deepcopy
from random import Random


def draw(token, sample):
    r = Random("Q-approach-v1/" + token)
    out = {}
    for i in range(6):
        key = str(108000 + i)
        scene = sample(r, 1, False)
        # A dedicated single approach, not a double-entry or stop benchmark.
        scene["family"] = "single_approach"
        scene["lagged"] = bool(i % 2)
        actor = scene["traffic"][1]
        scene["traffic"][0]["moves"] = []
        v = scene["ego_v"]
        tick = r.randint(10, 17)
        duration = r.randint(19, 23)
        lane = 2 * ((i // 2 + i) % 2)
        scene["traffic"][0]["lane"] = 2 - lane
        edge = lane + (1 - lane) * r.uniform(0.30, 0.34)
        actor.update(
            lane=lane,
            dx=r.uniform(11, 15),
            v=v + r.uniform(0.05, 0.35),
            speeds=[
                [tick + 9, v - r.uniform(1.4, 2.25)],
                [tick + duration + 12, r.uniform(8.5, 9.2)],
            ],
            moves=[[tick, edge, duration]],
        )
        for kind in ("withdraw", "enter", "pause"):
            p = deepcopy(scene)
            car = p["traffic"][1]
            delay = 7 if kind == "pause" else 0
            car["moves"].append(
                [tick + duration + delay, lane if kind == "withdraw" else 1, 24]
            )
            out[key + "-" + kind] = p
    return out


def observe(data):
    script = data["params"]["traffic"][1]
    start = script["moves"][0][0]
    source = script["lane"]
    window = data["rows"][start : start + 85]
    offset = [abs(r[9][1][1] + 3.5 * source) for r in window]
    crossing = next((i for i, d in enumerate(offset) if d >= 1.75), None)
    brake = next(
        (
            i
            for i in range(len(window) - 2)
            if all(r[2] < -0.04 for r in window[i : i + 3])
        ),
        None,
    )
    final = script["moves"][-1][1]
    centred = len(window) == 85 and all(
        abs(r[9][1][1] + 3.5 * final) < 0.35 for r in window[-6:]
    )
    actual = (
        max(offset, default=0) > 0.65
        and centred
        and ((crossing is not None) == (final == 1))
    )
    return dict(
        exercised=actual,
        crossed=crossing,
        first_brake=brake,
        brake_lead_s=None
        if brake is None or crossing is None
        else (crossing - brake) * 0.1,
        excursion=max(offset, default=None),
        min_speed=min((r[1] for r in window), default=None),
        brake_samples=sum(r[2] < -0.04 for r in window),
    )
