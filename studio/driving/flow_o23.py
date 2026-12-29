"""Local headway recovery inside a close platoon (metres, seconds, 10 Hz)."""

from math import inf

import flow_h23 as slots
import flow_k23

hint = flow_k23.hint

# A long wait can make a larger gap preferable to a slightly faster lead.
MIN_BLOCK = 100
LOOKAHEAD = 12.0


def platoon(car, states, lane):
    """Only consider a car boxed in near cruise, with no clear speed trend."""
    v = states[car][3]
    if abs(v - car.script["pace"]) > 0.5:
        return None
    neighbours = list(slots.neighbours(states, car, lane))
    front, lead = min(((x, u) for x, u, _ in neighbours if x > 0), default=(inf, inf))
    rear, tail = min(((-x, u) for x, u, _ in neighbours if x < 0), default=(inf, inf))
    if max(front, rear) > 5 + 1.6 * v or max(abs(lead - v), abs(tail - v)) > 0.5:
        return None
    return front, lead


def headway_bid(car, states, lane, dest, gap, leader):
    """Check both endpoints of every linear trajectory during the crossing."""
    s, _, _, v = states[car]
    front = pace = reserve = inf
    follower = None
    for dx, speed, other in slots.neighbours(states, car, dest):
        end = dx + (speed - v) * slots.HORIZON
        if dx > 0:
            if min(dx, end) < 32:
                return None
            if dx < front:
                front, pace = dx, speed
        else:
            room = min(-dx, -end)
            if room < 16:
                return None
            if room < reserve:
                reserve, follower = room, other

    # K handles clear lanes and speed gains. Consider only the remaining
    # case where a small loss of pace still buys sustained extra space.
    if not leader - 1 <= pace < leader - 0.4 or pace < car.script["pace"] - 0.5:
        return None
    extra = front - gap + (pace - leader) * LOOKAHEAD
    if extra < 8:
        return None
    return slots.Bid(car, s, lane, dest, extra, follower, reserve)


def adapt(tm, tick):
    flow_k23.adapt(tm, tick)
    if tick < slots.START or tick % slots.STEP:
        return
    # Give every ordinary K offer, active transition and yield priority.
    cars, states = tm._traffic_vehicles, tm.observed
    reserved = [
        states[c][0]
        for c in cars
        if c.offer is not None
        or c.yield_until > tick
        or (c.script["moves"] and c.script["moves"][-1][0] + slots.DURATION + 6 > tick)
    ]
    # A yielding follower may be up to one neighbour scan behind the
    # original bidder. Keep the ordinary reservation around both cars.
    yielding = [states[c][0] for c in cars if c.yield_until > tick]
    bids = []
    for car in cars:
        if car.blocked < max(MIN_BLOCK, car.script["patience"]):
            continue
        s, d, _, speed = states[car]
        lane = round(-d / slots.WIDTH)
        if car.free_after > tick or speed < 4.6 or abs(d + lane * slots.WIDTH) > 0.3:
            continue
        if any(abs(s - x) < 56 for x in reserved):
            continue
        if any(abs(s - x) < 56 + 80 for x in yielding):
            continue
        source = platoon(car, states, lane)
        if source is None:
            continue
        for dest in (lane - 1, lane + 1):
            if 0 <= dest < 3:
                bid = headway_bid(car, states, lane, dest, *source)
                if bid:
                    bids.append(bid)
    for bid in sorted(bids, key=lambda b: (-b.utility, -b.station, b.source)):
        if any(abs(bid.station - x) < 56 for x in reserved):
            continue
        reserved.append(bid.station)
        car = bid.car
        if getattr(car, "room_offer", None) != (bid.destination, tick - slots.STEP):
            car.room_offer = (bid.destination, tick)
            continue
        car.script["moves"].append([tick, bid.destination, slots.DURATION])
        car.blocked = 0
        car.room_offer = None
        car.free_after = tick + 275
        tm.flow_events.append([tick, "start", cars.index(car), bid.destination])
