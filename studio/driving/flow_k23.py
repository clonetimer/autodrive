"""Recovery from a speed wave once the downstream stream opens up."""

import flow_h23
from planner_a23 import clip


def opening(states):
    # Use only measured positions and speeds, with no reference vehicle.
    if len(states) < 2:
        return 0.0
    (s, v), (x, _) = sorted(((s, v) for s, _, _, v in states), reverse=True)[:2]
    return clip((s - x - 12) / 13, 0, 1) * clip((v - 9.4) / 0.5, 0, 1)


def adapt(tm, tick):
    flow_h23.adapt(tm, tick)
    if tick < flow_h23.START or tick % flow_h23.STEP:
        return
    target = opening(tm.observed.values())
    level = 0.0 if tick == flow_h23.START else tm.discharge
    tm.discharge = level + clip(target - level, -0.09, 0.18)
    for car in tm._traffic_vehicles:
        car.discharge = tm.discharge


def hint(car, tick):
    d, rate, lat, speed = flow_h23.hint(car, tick)
    if tick >= flow_h23.START and tick >= car.yield_until:
        recovery = car.discharge
        pace = min(11.5, car.script["pace"] + 1.3)
        speed += recovery * max(0.0, pace - speed)
    return d, rate, lat, speed
