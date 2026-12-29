"""Delay a new move if a close follower can take the same opening."""

from planner_a23 import front


def shared_exit(v, source, destination):
    """A receiving-lane follower is falling back behind our own follower."""
    x, u = max(((x, w) for x, w in source if x < 0), default=(-500, 0))
    if not (0 < -x - 5 < 1.6 * u and abs(v - u) < 1.5):
        return False
    gap, lead = front(0, destination)
    if gap < 12 or lead < v + 1:
        return False
    # The two rear vehicles could form a new slot during the first half
    # of our crossing. Require direct evidence that its back edge recedes.
    z, tail = max(((z, w) for z, w in destination if z < 0), default=(-500, 0))
    space = x - z - 5
    gain = 2 * (u - tail)
    return 5 < space < 15 and gain >= 2 and space + gain > 8


class NavigationMixin:
    def contested(self, b, v, cars, s):
        # Called on new votes only. A follower on the outside has only
        # one passing lane. Do not spend the last navigation reserve waiting.
        a = self.lane
        if (
            a in (0, len(cars) - 1)
            and self.goal is not None
            and abs(self.goal - b) < abs(self.goal - a)
            and self.deadline - s > max(310, 30 * v)
            and shared_exit(v, cars[a], cars[b])
        ):
            self.yielding_until = self.tick + 30
            return True
        return super().contested(b, v, cars, s)

    def gap_plan(self, s, v, cars, b):
        cap, ready = super().gap_plan(s, v, cars, b)
        # After detecting a shared bid, keep waiting for the follower to
        # establish its new lane, not accelerating to chase the same pocket.
        if (
            self.neighbour == b and self.lane == self.target and not self.recover
            and self.tick < getattr(self, "yielding_until", -1) and v >= 4.5
            and self.deadline - s > max(310, 30 * v)
        ):
            return min(cap, v), False
        return cap, ready
