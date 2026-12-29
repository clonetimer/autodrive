"""Reserve an opening before a guided crossing. SI units at 10 Hz."""

from navigation_q23 import NavigationMixin as PreviousNavigation
from navigation_q23 import shared_exit
from planner_a23 import front, speed_limit


def queue_follower(v, pedal, source, destination):
    """An outer-lane follower can take the open slot as a queue accelerates."""
    dx, u = max(((x, w) for x, w in source if x < 0), default=(-500, 0))
    gap, pace = front(0, destination)
    return (
        4.5 <= v < 8.0
        and pedal > 0.3
        and 0 < -dx - 5 < 1.9 * u
        and 0 < v - u < 2.0
        and front(0, source)[0] > 25
        and gap >= 10
        and pace > v + 1
        and not any(-25 < x < 0 for x, _ in destination)
    )


class NavigationMixin(PreviousNavigation):
    _launch_hold = None
    _shared_slot = None

    def _can_wait(self, s, v, a, b):
        return (
            self.target == self.lane == a
            and not (self.recover or self.required or self.zones)
            and a in (0, self.n - 1)
            and self.goal is not None
            and abs(self.goal - b) < abs(self.goal - a)
            and self.deadline - s > max(310, 30 * v)
        )

    def contested(self, b, v, cars, s):
        a = self.lane
        if self._can_wait(s, v, a, b):
            # A close follower may not yet show lateral motion when the first
            # four safe-entry votes arrive. Give it 1.6 s to reveal its path.
            if queue_follower(v, self.pedal, cars[a], cars[b]):
                self._launch_hold = (a, b, self.tick + 16)
            if self._holding(a, b):
                return True
            if shared_exit(v, cars[a], cars[b]):
                # Remember this lane pair for up to 20 s while waiting.
                # This record has no veto authority after the Q check clears.
                self._shared_slot = (a, b, self.tick + 200)
                return True
        return super().contested(b, v, cars, s)

    def _holding(self, a, b):
        hold = self._launch_hold
        return hold is not None and hold[:2] == (a, b) and self.tick < hold[2]

    def gap_plan(self, s, v, cars, b):
        cap, ready = super().gap_plan(s, v, cars, b)
        if (
            self.neighbour == b
            and v >= 4.5
            and self._holding(self.lane, b)
            and self._can_wait(s, v, self.lane, b)
        ):
            # Yield with a speed ceiling. Never relax the base braking cap.
            return min(cap, v), False
        return cap, ready

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
        if self.target != self.lane or self.recover:
            self._launch_hold = self._shared_slot = None
        if self._shared_slot is None:
            return
        a, b, until = self._shared_slot
        if i >= until or not self._can_wait(s, v, a, b):
            self._shared_slot = None
            return
        if self.neighbour == b and self.nav_cap is not None and self.nav_cap > v >= 4.5:
            # A slot can be feasible while a separate safety veto delays entry.
            # Limit new acceleration by the receiving leader's following pace.
            # Never request extra braking or authorise the crossing here.
            gap, u = front(0, cars[b])
            if gap > 0:
                self.nav_cap = min(self.nav_cap, max(v, speed_limit(v, gap, u)))
