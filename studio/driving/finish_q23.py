"""Arrival-aware elective changes. Quantities are in metres and seconds."""

from maneuver import runout
from planner_a23 import clip, front, speed_limit


def crossing(speed):
    """Upper envelope of the ordinary distance-based change profile."""
    return max(17.0, 3.76 * speed)


def minimum_runout(speed):
    """Include the return path when a crossing is cancelled about halfway."""
    # Relief uses 3.76 s outbound and 3.5 s for a retreat. The early
    # abort window ends near the midpoint. Also reserve the final 12 frames.
    length = crossing(speed)
    retreat = 0.55 * length + max(11.0, 3.5 * speed)
    return max(length, retreat) + 1.2 * speed


def arrival_time(v, cap, current, destination, distance):
    """Estimate travel time over the finite remaining distance with ACC.

    The source leader still
    limits travel until the ego body clears the lane, at about 70% of the
    quintic profile. Extrapolate at final speed after eight seconds using
    a 1 m/s floor for a stalled queue. This is a ranking estimate.
    """
    if distance <= 0:
        return 0.0
    path = 0.0
    overlap = 0.70 * crossing(v)
    for k in range(32):
        goal = cap
        for gap, speed in (current, destination) if path < overlap else (destination,):
            goal = min(goal, speed_limit(v, gap + speed * k * 0.25 - path, speed))
        v = max(0.0, v + 0.25 * clip((goal - v) * 1.4, -3.5, 1.6))
        path += 0.25 * v
        if path >= distance:
            return k * 0.25 + 0.25 - (path - distance) / v
    return 8.0 + (distance - path) / max(1.0, v)


class FinishMixin:
    """Shorten the historical reserve only for an advantageous settled pass."""

    def voluntary_room(self, s, v):
        if not self.road:
            return True
        left = self.road.route.get("finish", float("inf")) - s
        return left >= minimum_runout(v)

    def enough_runout(self, s, v, b, cars):
        if not self.road:
            return True
        left = self.road.route.get("finish", float("inf")) - s
        if left >= runout(v):
            return True
        # Under strong acceleration the planner may extend the path.
        # Do not discount its original reserve during that transition.
        if (
            self.goal is not None
            or self.zones
            or self.preview
            or self.prebrake
            or self.switches
            or self.pedal > 0.15
            or v < 4.5
            or left < minimum_runout(v)
        ):
            return False
        current = front(0, cars[self.lane])
        dest = front(0, cars[b])
        # Require half a second to react, a 3 m standstill gap and
        # room to slow to either observed leader at 2.5 m/s².
        for gap, speed in (current, dest):
            if gap < 3 + 0.5 * v + max(0, v * v - speed * speed) / 5:
                return False
        limit = min(self.limit, self.preview_limit(s, self.centers[b], v))
        arrival = arrival_time(v, limit, current, dest, left)
        stay = arrival_time(v, self.limit, current, current, left)
        return stay - arrival >= 0.5
