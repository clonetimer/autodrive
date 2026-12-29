"""Retain free speed briefly when the front of a traffic wave pulls away.

Dispatch exactly the same physical drivers as O. The downstream signal is
symmetric over all vehicles, without designating a reference driver. It lifts
a free-speed ceiling only. Negotiated yields and physical car following
continue to determine every actual steering and longitudinal command.
"""

import flow_o23
from flow_h23 import START, STEP
from planner_a23 import clip

hint = flow_o23.hint

# A single opening between lane changes is too brief to confirm a release.
# Observe for 5 s at 10 Hz. Hold the release over roughly two slow waves
# (145 ticks each) so the adjacent lanes can actually clear the queue.
OPEN_TICKS = 50
HOLD_TICKS = 285


def pulling_away(states):
    """Downstream free flow, using only the first two measured stations."""
    leaders = sorted(((s, v) for s, _, _, v in states), reverse=True)[:2]
    if len(leaders) < 2:
        return False
    (front, speed), (second, _) = leaders
    return speed > 9.5 and front - second > 14.0


def adapt(tm, tick):
    flow_o23.adapt(tm, tick)
    if tick < START or tick % STEP:
        return

    if tick == START:
        tm.open_ticks = 0
        tm.release_until = tick
        tm.release_level = 0.0
    if pulling_away(tm.observed.values()):
        tm.open_ticks += STEP
    else:
        tm.open_ticks = 0
    if tm.open_ticks >= OPEN_TICKS:
        tm.release_until = tick + HOLD_TICKS

    # Hysteresis allows a driver to complete a pass without immediately losing
    # the speed advantage once the longitudinal separation starts shrinking.
    increment = 0.15 if tick < tm.release_until else -0.075
    tm.release_level = clip(tm.release_level + increment, 0, 1)
    for car in tm._traffic_vehicles:
        car.discharge = max(tm.release_level, car.discharge)
