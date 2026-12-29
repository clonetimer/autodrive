"""Slew the speculative slot-matching speed, upstream of safety limits."""

from planner_a23 import front


class SmoothApproachMixin:
    def gap_plan(self, s, v, cars, b):
        cap, ready = super().gap_plan(s, v, cars, b)
        self.approach_shaped = False
        # A usable slot, a crossing and a route deadline all take priority.
        if (
            ready
            or self.neighbour != b
            or self.target != self.lane
            or self.recover
            or self.held
            or self.standstill
            or self.switches
            or self.preview
            or self.prebrake
            or self.tick <= max(self.sweep_until, self.launch_until, self.hard_until)
            or self.deadline - s < max(350, 32 * v)
            or v < 4.5
            or self.pedal > -0.02
            or cap >= v - 1.6
        ):
            return cap, ready

        gap, lead = front(0, cars[self.lane])
        # Reserve a further 2.5 s of closing distance over the normal
        # following target. Only smooth a sustained braking demand beyond
        # the ordinary 1.6 m/s fallback reduction of the slot matcher.
        if gap <= max(10, 3 + 1.35 * v + 2.5 * max(0.0, v - lead)):
            return cap, ready

        # Invert the ordinary ACC brake law (gain 1.35, authority 16).
        # Build the slot request at most as fast as the controller normally
        # releases the brake. The road, follow and emergency limits below
        # this layer retain their original authority and timing.
        step = 0.038
        floor = v - (step - min(0.0, self.pedal)) * 16 / 1.35
        eased = min(self.limit, self.preview_limit(s, self.centers[self.lane], v), floor)
        self.approach_shaped = eased > cap
        return max(cap, eased), ready
