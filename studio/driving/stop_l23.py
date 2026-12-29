"""Predict the end of a low-speed queue stop (SI units, 10 Hz)."""

from planner_a23 import front


class StoppingMixin:
    stop_coast_until = -1

    last_speed = None
    unwind_loss = 0.0
    cushion = 0.10

    def release_preview(self, v):
        return (
            self.pedal > -0.2
            or self.unwind_loss <= 0
            or v <= self.unwind_loss + self.cushion
        )

    def control(self, goal, v, cars, lanes, enter):
        # At an established braking plateau integrate a triangular ramp
        # from measured deceleration to zero at the pedal release rate.
        decel = (self.last_speed - v) * 10 if self.last_speed is not None else 0
        self.last_speed = v
        self.unwind_loss = max(0, decel) * 0.05 * abs(self.pedal) / 0.038

        a = self.lane
        gap, u = front(0, cars[a])
        following = (
            self.target == a
            and not self.required
            and not self.recover
            and not self.held
            and not self.switches
            and a not in enter
            and self.tick > self.hard_until
        )
        # A queue leader decelerating to rest within one second can leave
        # too little time to unwind a speculative adjacent-lane pulse.
        # Demand 3 m residual space even with no further leader travel,
        # 350 ms latency and only 2 m/s² of effective deceleration.
        if (
            following
            and self.preview
            and self.release_preview(v)
            and self.pedal < -0.20
            and 0.2 < v < 3.5
            and u < 4
            and max(5.5, 3 + v * v / 4 + 0.35 * v) < gap < 12
            and not any(
                0 < x < 20 and abs(lat) > 0.09 for x, _, _, lat, _ in self.tracks
            )
            and any(
                abs(x - gap - 5) < 0.1
                and abs(off - self.centers[a]) < 1.5
                and acc < -2.0
                and w + acc < 0.3
                for x, off, w, _, acc in self.tracks
            )
        ):
            self.preview = 0
            self.stop_coast_until = self.tick + 25

        # Avoid a short throttle pulse before the final stop. Allow crawl
        # and immediate restart. All emergency and hold checks run as usual.
        if not following or gap >= 12 or v < 0.6:
            self.stop_coast_until = -1
        elif self.tick <= self.stop_coast_until and u < v:
            goal = min(goal, v)
        return super().control(goal, v, cars, lanes, enter)
