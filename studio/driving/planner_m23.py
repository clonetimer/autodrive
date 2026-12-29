"""Long-horizon progress and shared-lane competition, measured state only."""

from collections import deque

from planner_a23 import front
from planner_l23 import PredictivePlanner
from stop_m23 import ApproachMixin


def corridor_progress(tracks, cap, horizon):
    """Upper progress bound imposed by each lead, including the next queue.

    Hold observed speeds for this strategic estimate. Measured acceleration
    is used by the short-horizon planner and the independent safety checks.
    """
    distance = horizon * cap
    for x, pace in tracks:
        if x > 0:
            distance = min(distance, x - 8 - 1.35 * min(cap, pace) + horizon * pace)
    return max(0, distance)


def rear_reserve(tracks, v):
    """Avoid relying on prompt acceleration to stay clear of a fast follower."""
    return all(-x - 12 * max(0, u - v) >= 5 + 1.35 * u for x, u in tracks if x < 0)


def rival(a, b, v, cars):
    """A nearby driver may race ego for the same unoccupied corridor."""
    g, _ = front(0, cars[a])
    gap, w = front(0, cars[b])
    # A close follower in the central queue can have the same escape route.
    if 0 < a < len(cars) - 1 and g < 16 and 6 <= v < 8 and w > v + 1.5:
        x, u = max(((x, u) for x, u in cars[a] if x < 0), default=(-500, 0))
        if x > -18 and u > v - 1:
            return True
    # A driver from the far side is blocked by its own leader, and the
    # space between us is better for that driver as well.
    far = 2 * b - a
    if not 0 <= far < len(cars):
        return False
    z, speed = front(0, cars[far])
    if not -2 < z < 10:
        return False
    separation, ahead = min(
        ((x - z - 5, u) for x, u in cars[far] if x > z + 5.1), default=(500, 12)
    )
    return (
        separation < 24
        and ahead < speed + 1.6
        and w >= max(speed, ahead) + 1
        and gap - z > separation + 5
    )


class HorizonPlanner(ApproachMixin, PredictivePlanner):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.losses = deque(maxlen=240)
        self.preferred = set()
        self.departed = None
        self.settled_at = -1
        self.delay_history = deque(maxlen=1200)

    def adequate_pace(self, b, v, g, u, gap, w, near):
        # The long-horizon preference can remove only the pace discount.
        # Slot feasibility, all occupancy vetoes and entry votes still apply.
        return b not in self.preferred and super().adequate_pace(
            b, v, g, u, gap, w, near
        )

    def track(self, i, s, d, yaw, v):
        before = self.lane
        out = super().track(i, s, d, yaw, v)
        if before != self.lane:
            self.departed = before
            self.settled_at = i
            self.losses.clear()
            self.delay_history.clear()
        return out

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        self.preferred.clear()
        a = self.lane
        if not self.recover and self.target == a and not self.zones:
            g, u = front(0, cars[a])
            loss = (
                0.1 * max(0, self.limit - v)
                if v > 0.7 * self.desired
                and abs(u - v) < 1.0
                and g < 25
                and u < self.limit
                else 0.0
            )
            self.losses.append(loss)
            self.delay_history.append(loss > 0)
            # A start or a stop wave can accumulate a large distance deficit
            # quickly. Require 16 s of actual pace-matched following, too.
            sustained = (
                sum(self.losses) >= 16
                and sum(x > 0 for x in self.losses) >= 160
                # Require recurring loss over a longer period. The ordinary
                # planner remains responsible for transient slowdowns.
                and len(self.delay_history) >= 900
                and sum(self.delay_history) >= 600
            )
            # After a guided hop, give a close, speed-matched follower
            # time to reveal which lane it wants. Never extend this wait
            # into a short navigation approach or a manoeuvre in progress.
            if (
                self.committed
                and self.goal is not None
                and self.departed is not None
                and self.goal - a == a - self.departed
                and self.deadline - s > max(450, 45 * v)
                and i - self.settled_at < 50
                and any(-22 < x < 0 and abs(v - speed) < 1.5 for x, speed in cars[a])
            ):
                block.add(self.goal)
            for b in (a - 1, a + 1):
                if not 0 <= b < self.n:
                    continue
                returning = (
                    b == self.departed
                    and i - self.settled_at < 150
                    and u >= 0.8 * self.desired
                    and abs(v - u) < 0.6
                )
                if returning or rival(a, b, v, cars):
                    value[b] = min(value[b], value[a])
                    continue
                if (
                    not sustained
                    or self.committed
                    or b in rear | block | enter
                    or a in enter
                    or not 0.7 * self.desired < v < self.limit
                    or g > 21
                    or u > self.limit - 0.6
                    or front(0, cars[b])[0] < 60
                    or best[b][2] < 3
                    or not rear_reserve(cars[b], v)
                ):
                    continue
                cap = min(self.limit, self.preview_limit(s, self.centers[b], v))
                src, dest = cars[a], cars[b]
                # Reserve four seconds of travel for the lane change.
                gain = min(
                    corridor_progress(dest, cap, t)
                    - corridor_progress(src, self.limit, t)
                    for t in (12, 16)
                ) - 4 * max(0, cap - u)
                if gain > 6:
                    self.preferred.add(b)
                    value[b] += min(3, 0.25 * gain)
        return super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
