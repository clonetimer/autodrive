"""Anticipate same-lane followers competing for a navigation opening."""
from planner_a23 import front


def shared_exit(v, source, destination):
    """Can a close follower fit in the same fast gap as ego?"""
    x, u = max(((x, speed) for x, speed in source if x < 0), default=(-500, 0))
    if x < -(5 + 1.6 * max(u, v)) or u < v - 1.5:
        return False
    gap, lead = front(0, destination)
    return gap > 12 and lead > v + 1 and all(
        x - z > 10 and x - z + 2 * (u - speed) > 10
        for z, speed in destination if z < 0
    )


class NavigationMixin:
    def contested(self, b, v, cars, s):
        if (
            self.goal is not None
            and abs(self.goal - b) < abs(self.goal - self.lane)
            and self.deadline - s > max(310, 30 * v)
            and (self.committed or front(0, cars[self.lane])[0] < 18)
            and shared_exit(v, cars[self.lane], cars[b])
        ):
            return True
        return super().contested(b, v, cars, s)
