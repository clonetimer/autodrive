"""Long-route car following and lane negotiation, local simulation only.

The flow speed envelope uses the present downstream edge of the traffic
stream. All manoeuvres use measured neighbour states. No ego-relative
targets, scheduled overtakes, teleports or success-counter feedback.
"""

from math import sin
from typing import NamedTuple

from planner_a23 import clip
from route_e23 import WIDTH
from route_f23 import reference

START = 850
STEP = 5
DURATION = 43
HORIZON = DURATION / 10
CLEAR = 14.0


class Bid(NamedTuple):
    car: object
    station: float
    source: int
    destination: int
    utility: float
    follower: object
    reserve: float


def free_speed(driver, tick, lag):
    """Leave a slow wave at the front and allow the tail to catch up."""
    phase = (tick + driver["offset"]) % driver["period"]
    # Variation in a driver's desired speed is independent of neighbours.
    wave = clip(min(phase, 145 - phase) / 22, 0, 1)
    cruise = driver["pace"] - (driver["pace"] - driver["slow"] + 1.6) * wave
    recovery = clip((lag - 65) / 100, 0, 1)
    cap = 8.7 + min(2.8, lag * 0.04)
    return min(cap, cruise + recovery * 1.9)


def hint(car, tick):
    d, rate, lateral, speed = reference(car.script, tick)
    if tick >= START:
        speed = free_speed(car.script, tick, car.lag)
        # A willing follower may briefly open a slot. Existing following
        # and physical braking protection are applied after this ceiling.
        if tick < car.yield_until:
            speed = min(speed, car.soft_cap)
    return d, rate, lateral, speed


def neighbours(states, car, lane):
    s = states[car][0]
    center = -lane * WIDTH
    for other, (pos, d, h, u) in states.items():
        dx = pos - s
        if other is car or abs(dx) >= 80:
            continue
        if min(abs(d - center), abs(d + u * sin(h) * 1.1 - center)) < 2.4:
            yield dx, u, other


def opportunity(car, states, lane, dest, gap, u):
    """Reject crossing trajectories. Both endpoints bound linear motion."""
    s, _d, _, v = states[car]
    ahead, leader = 80.0, 12.0
    follower = None
    rear = 80.0
    for dx, speed, other in neighbours(states, car, dest):
        end = dx + (speed - v) * HORIZON
        if dx > 0:
            if min(dx, end) < CLEAR:
                return None
            if dx < ahead:
                ahead, leader = dx, speed
        else:
            room = min(-dx, -end)
            if room < 10.5 or -dx < 12:
                return None
            if room < rear:
                rear, follower = room, other
    if ahead <= gap + 6 or leader < u - 0.4:
        return None
    # Reward the driver's extra progress; discount tight rear clearances.
    gain = min(ahead - gap, 35) * 0.17 + min(leader - u, 2) + min(car.blocked / 100, 2)
    gain -= max(0, 20 - rear) * 0.16
    return Bid(car, s, lane, dest, gain, follower, rear) if gain > 0 else None


def adapt(tm, tick):
    if tick < START or tick % STEP:
        return
    cars, states = tm._traffic_vehicles, tm.observed
    front = max(q[0] for q in states.values())
    reserved = []
    for car in cars:
        s = states[car][0]
        car.lag = max(0, front - s)
        if car.script["moves"] and car.script["moves"][-1][0] + DURATION + 6 > tick:
            reserved.append(s)
    bids = []
    for car in cars:
        s, d, _, v = states[car]
        lane = round(-d / WIDTH)
        if (
            car.free_after > tick
            or car.yield_until > tick
            or v < 4.6
            or abs(d + lane * WIDTH) > 0.3
        ):
            continue
        gap, u = min(
            ((dist, w) for dist, w, _ in neighbours(states, car, lane) if dist > 0),
            default=(100, 12),
        )
        if gap < 32 and car.script["pace"] > u + 0.25:
            car.blocked = min(200, car.blocked + STEP)
        else:
            car.blocked = max(0, car.blocked - STEP)
        if car.blocked < car.script["patience"]:
            car.offer = None
            continue
        options = []
        for dest in (lane - 1, lane + 1):
            if 0 <= dest < 3:
                trial = opportunity(car, states, lane, dest, gap, u)
                if trial is not None:
                    options.append(trial)
        if options:
            bids.append(max(options, key=lambda b: b.utility))
        else:
            car.offer = None
    # Evaluate everyone from the same snapshot, then arbitrate overlapping
    # paths by urgency and attainable gain, independently of spawn order.
    for bid in sorted(bids, key=lambda b: (-b.utility, -b.station, b.source)):
        car = bid.car
        if any(abs(bid.station - x) < 56 for x in reserved):
            car.offer = None
            continue
        if bid.reserve < CLEAR:
            other = bid.follower
            if other not in cars or other.free_after > tick or other.yield_until > tick:
                car.offer = None
                continue
            # Only the simulated participant decides to yield, never ego.
            _pos, off, _, speed = states[other]
            willing = all(
                dx >= 0 or (-dx > 18 and w < speed + 1)
                for dx, w, _ in neighbours(states, other, bid.destination)
            )
            if willing and speed > 7 and abs(off + bid.destination * WIDTH) < 0.3:
                other.yield_until = tick + 20
                other.soft_cap = speed - 1.2
                reserved.append(bid.station)
                tm.flow_events.append(
                    [tick, "yield", cars.index(other), cars.index(car)]
                )
            car.offer = None
            continue
        reserved.append(bid.station)
        if car.offer != (bid.destination, tick - STEP):
            car.offer = (bid.destination, tick)
            continue
        car.script["moves"].append([tick, bid.destination, DURATION])
        car.offer = None
        car.blocked = 0
        car.free_after = tick + 275
        tm.flow_events.append([tick, "start", cars.index(car), bid.destination])
