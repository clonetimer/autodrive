"""Distinguish a brief parallel speed correction from an actual lane incursion."""

from planner_a23 import front


class BrakeMixin:
    previous_preview = False
    confirm_at = -1

    def assess(self, v, y, yaw, cars, tracks):
        self.previous_preview = bool(self.preview)
        return super().assess(v, y, yaw, cars, tracks)

    def parallel_correction(self, v, cars, enter):
        a = self.lane
        if (
            len(self.tracks) != len(self.intents)
            or self.target != a
            or self.recover
            or self.required
            or self.held
            or self.nav_cap is not None
            or self.switches
            or self.prebrake
            or a in enter
            or self.tick <= max(self.hard_until, self.sweep_until, self.launch_until)
            or v < 8.0
            or self.pedal > 0.045
            or self.pedal < (-0.095 if self.confirm_at == self.tick else -0.05)
        ):
            return False
        gap, u = front(0, cars[a])
        if gap < 3 + 1.2 * v or u < v - 0.5:
            return False

        # A single moderate deceleration sample can trigger five ticks of
        # full speculative braking. Only shorten that pulse when every
        # nearby car is still centred, pace-matched and moving straight.
        found = False
        for intent, (x, y, speed, lateral, acc) in zip(
            self.intents, self.tracks, strict=True
        ):
            if not 0 < x < 5 + 1.6 * v:
                continue
            if (
                abs(y - self.centers[intent.lane]) > 0.25
                or abs(lateral) > 0.09
                or abs(intent.lateral) > 0.09
                or intent.evidence > 0.1
                or acc < -3.5
                or speed < v - 0.8
            ):
                return False
            if abs(a - intent.lane) == 1 and acc < -2.5 and speed < v:
                found = True
        return found or self.confirm_at == self.tick

    def control(self, goal, v, cars, lanes, enter):
        # Keep all five ticks armed until the next observation confirms
        # a benign correction. A fresh trigger or lateral movement always
        # returns to the original rate and duration immediately.
        new = self.preview == 5 and not self.previous_preview
        confirming = self.preview == 4 and self.tick == self.confirm_at
        if not ((new or confirming) and self.parallel_correction(v, cars, enter)):
            return super().control(goal, v, cars, lanes, enter)

        if new:
            self.confirm_at = self.tick + 1
        else:
            self.preview = 1
        rate = self.preview_rate
        self.preview_rate = 0.045
        try:
            return super().control(goal, v, cars, lanes, enter)
        finally:
            self.preview_rate = rate
