"""Evaluate repeated discretionary manoeuvres and adjacent platoons (10 Hz, SI)."""

from brake_n23 import BrakeMixin
from planner_a23 import front
from planner_m23 import HorizonPlanner, corridor_progress


def return_margin(origin, destination, limit, cap, lead, elapsed, repeated=False):
    """Estimated extra metres, allowing for lane overlap and a recent crossing.

    During four seconds of overlap the old leader still constrains acceleration.
    Charge a declining opportunity cost for crossing back. A sufficiently
    strong gain can therefore justify an early return.
    """
    benefit = min(
        corridor_progress(destination, cap, t) - corridor_progress(origin, limit, t)
        for t in (8, 12, 16)
    )
    overlap = 4 * max(0.0, cap - lead)
    burden = (1.7 if repeated else 1.1) * max(0, 24.0 - elapsed)
    return benefit - overlap - burden


def shared_opening(a, b, v, cars):
    """A car ahead on the other side may also seek the middle lane."""
    far = 2 * b - a
    if not 0 <= far < len(cars) or front(0, cars[a])[0] >= 20:
        return False
    z, u = front(0, cars[far])
    if not 0 < z < 15 or u >= v + 1:
        return False
    gap, w = front(0, cars[b])
    h, p = front(z + 5, cars[far])
    return h < 15 and p < u + 0.5 and w > u + 1.5 and gap - z - 5 < 22


class StablePlanner(BrakeMixin, HorizonPlanner):
    def control(self, goal, v, cars, lanes, enter):
        held, old = self.standstill, self.pedal
        goal, urgent = super().control(goal, v, cars, lanes, enter)
        gap, speed = front(0, cars[self.lane])
        # In a stopped queue, use the first sign of motion to unload the
        # hold brake progressively. Retain light braking, the standstill latch
        # and the two-observation requirement for positive acceleration.
        self.unloading = (
            held
            and self.standstill
            and not urgent
            and self.target == self.lane
            and not self.recover
            and not self.required
            and not self.switches
            and not self.prebrake
            and not self.preview
            and self.lane not in enter
            and 0.12 < speed < 2
            and gap > 9
            and v < 0.1
            and -0.061 <= self.pedal < 0
            and self.tick > self.hard_until
        )
        if self.unloading:
            self.pedal = max(self.pedal, min(-0.005, old + 0.038))
        return goal, urgent

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        a = self.lane
        self.wait_reasons = set()
        # Only discount an elective opportunity. Required gap selection,
        # ongoing transitions, braking and aborts still use their own guards.
        if (
            self.target == a
            and not self.recover
            and not self.zones
            and not self.committed
        ):
            gap, lead = front(0, cars[a])
            for b in (a - 1, a + 1):
                if not 0 <= b < self.n or value[b] <= value[a] + 1:
                    continue
                if shared_opening(a, b, v, cars):
                    self.wait_reasons.add("shared_opening")
                    value[b] = min(value[b], value[a])
                age = (i - self.settled_at) * 0.1
                # A second crossing away from the navigation lane also
                # commits us to an extra crossing on the way back.
                detour = (
                    self.goal is not None
                    and self.departed == self.goal
                    and abs(b - self.goal) > abs(a - self.goal)
                )
                if (b == self.departed or detour) and age < 24 and gap < 35:
                    cap = min(self.limit, self.preview_limit(s, self.centers[b], v))
                    # Another completion in the last minute increases the
                    # cost of crossing back, even if it was not a reversal.
                    repeated = (
                        sum(
                            t > i - 600 and kind == "complete"
                            for t, kind, *_ in self.events
                        )
                        >= 2
                    )
                    if (
                        return_margin(
                            cars[a],
                            cars[b],
                            self.limit,
                            cap,
                            lead,
                            age,
                            repeated or detour,
                        )
                        < 0
                    ):
                        self.wait_reasons.add("detour" if detour else "recent_change")
                        value[b] = min(value[b], value[a])
        return super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
