"""Complete a decelerating queue approach without reopening the throttle (10 Hz)."""

from planner_a23 import front


class ApproachMixin:
    finishing = False
    previous_pedal = 0.0
    previous_loss = 0.0
    no_creep_until = -1

    def release_preview(self, v):
        # An adjacent-lane braking pulse can recur one tick into release.
        # Do not re-arm solely because unloading the pedal reduced the
        # estimated ramp integral. Retain just the prior tick's estimate.
        if (
            self.preview
            and self.previous_pedal < self.pedal < -0.20
            and 0 < self.unwind_loss < self.previous_loss
            and v <= self.previous_loss + self.cushion
        ):
            return True
        return super().release_preview(v)

    def control(self, goal, v, cars, lanes, enter):
        self.previous_loss = self.unwind_loss
        incoming = self.pedal
        a = self.lane
        gap, u = front(0, cars[a])
        # Keep the normal low-speed approach unless the stop has been
        # predicted recently and the ego is still braking behind its leader.
        if (
            self.target != a
            or self.recover
            or self.required
            or self.held
            or u >= 1.0
            or gap >= 12
            or v > 1.3
        ):
            self.finishing = False
        elif (
            self.tick <= self.stop_coast_until
            and 0 <= v < 1.2
            and gap > 8
            and self.pedal < 0
        ):
            self.finishing = True

        # A preview can also expire naturally before the leader stops.
        # While still rolling, coast into the existing stopping envelope
        # instead of requesting throttle for a short residual gap.
        if (
            self.target != a
            or self.required
            or self.recover
            or self.held
            or u >= 0.4
            or not 8 < gap < 12
            or not 0.6 < v < 2.0
        ):
            self.no_creep_until = -1
        elif self.previous_pedal < self.pedal <= 0:
            self.no_creep_until = self.tick + 25

        if self.finishing:
            goal = 0.0
        elif self.tick <= self.no_creep_until:
            goal = min(goal, v)
        goal, urgent = super().control(goal, v, cars, lanes, enter)
        self.previous_pedal = incoming
        if self.finishing:
            # Apply only a brake floor. Any stronger protective request wins.
            self.pedal = min(self.pedal, -0.06)
        return goal, urgent
