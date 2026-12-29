"""Apply a gentler brake ramp to well-separated, pace-matched traffic."""


class BrakeComfortMixin:
    measured_gain = 0.0

    def control(self, goal, v, cars, lanes, enter):
        # Vehicle brake authority varies across simulation instances. A
        # vanishingly small command cannot provide a useful response estimate.
        self.measured_gain = (
            (self.last_speed - v) * 10 / -self.pedal
            if self.last_speed is not None and self.pedal <= -0.02
            else 0.0
        )
        return super().control(goal, v, cars, lanes, enter)

    def queue_brake_step(self, previous, v, gap, u, enter):
        hard = super().queue_brake_step(previous, v, gap, u, enter)
        a = self.lane
        # Only shape F.1's extra brake demand. The immediate braking,
        # cut-in and emergency requests still win the existing minimum.
        if (
            self.target != a
            or self.recover
            or self.required
            or self.held
            or self.standstill
            or self.switches
            or self.nav_cap is not None
            or a in enter
            or self.tick <= max(self.sweep_until, self.launch_until)
            or self.preview
            or self.prebrake
            or previous > -0.02
            or v < 5
            or u < 0.8 * v
        ):
            return hard

        # Six 0.10 steps reach the existing 0.56 request ceiling. It must be
        # capable of the assumed deceleration. Only use measured state.
        if self.measured_gain * 0.56 < 5:
            return hard
        # Retain four metres after a 0.6 s build-up at constant speed,
        # then model 5 m/s² braking against the leader's 6.5 m/s².
        reserve = 4 + 0.6 * v + v * v / 10 - u * u / 13
        if gap < max(reserve, 3 + 1.2 * v):
            return hard
        if any(
            abs(x - gap - 5) < 0.01
            and abs(off - self.centers[a]) < 0.35
            and abs(lat) < 0.09
            and acc >= -5
            for x, off, _, lat, acc in self.tracks
        ):
            return 0.10
        return hard
