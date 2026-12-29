"""Protect both following vehicles when preparing a navigation change (10 Hz)."""

from comfort_o23 import BrakeComfortMixin
from entry_o23 import EntryMixin
from planner_a23 import front
from planner_n23 import StablePlanner


def pinched_entry(v, gap, lead, pedal, slots):
    """Can a fast target-lane follower catch ego while its own leader slows it?

    Project at the current leader's pace through 4.5 s of overlap. Allow
    one second of moderate acceleration by the follower, then constant
    speed. Only veto a proposed start, never a transition already underway.
    """
    if gap >= 3 + 1.7 * v or lead >= v or pedal >= -0.02:
        return False
    for x, speed, acc in slots:
        if x < 0 and speed > v + 1:
            remaining = -x - 4.5 * (speed - lead) - 4 * min(1, max(0, acc))
            if remaining < 5 + 1.35 * speed:
                return True
    return False


def closing_follower(v, slots):
    """Screen current-lane rear pressure during a requested speed reduction."""
    x, speed, acc = max((row for row in slots if row[0] < 0), default=(-500, 0, 0))
    reserve = -x - 2 * max(0, speed - v) - 0.8 * max(0, acc)
    return reserve < 13 + 0.75 * speed


class IntegratedPlanner(BrakeComfortMixin, EntryMixin, StablePlanner):
    def recent_recovery(self):
        # Preserve the original moving-gap plan for the next two crossing
        # windows (2 x 15 s) after an abort, even if the first hop succeeds.
        # A neighbouring slot can move out of reach if we keep pacing for
        # the old follower. Existing entry vetoes and braking still apply.
        for frame, kind, *_ in reversed(self.events):
            if self.tick - frame >= 300:
                break
            if kind == "recovered":
                return True
        return False

    def gap_plan(self, s, v, cars, b):
        cap, ready = super().gap_plan(s, v, cars, b)
        self.protect_rear = self.hold_entry = False
        a = self.lane
        if self.target != a or self.recover or self.neighbour != b:
            return cap, ready

        gap, lead = front(0, cars[a])
        if ready:
            if pinched_entry(v, gap, lead, self.pedal, self.slots(b)):
                self.hold_entry = True
                return min(cap, v), False
            return cap, ready

        # A moving gap can make repeated yielding needlessly slow ego and
        # its follower. Only relax the navigation speed request while there
        # is room to wait. Never increase above measured speed or road caps.
        if (
            self.deadline - s >= max(350, 32 * v)
            and not self.switches
            and not self.preview
            and self.tick > self.sweep_until
            and not self.held
            and cap < v
            and gap > max(10, 3 + 1.45 * v)
            and lead >= v - 0.6
            and closing_follower(v, self.slots(a))
            and not self.recent_recovery()
        ):
            target = min(
                v,
                0.65 * self.desired,
                self.limit,
                self.preview_limit(s, self.centers[a], v),
            )
            self.protect_rear = target > cap
            cap = max(cap, target)
        return cap, False
