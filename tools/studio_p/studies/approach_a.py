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
            or cap >= v
        ):
            return cap, ready

        gap, lead = front(0, cars[self.lane])
        if gap <= max(10, 3 + 1.35 * v) or lead < v - 0.6:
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
