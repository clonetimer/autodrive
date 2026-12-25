"""Second straight-road revision. Preserve the original D controller for auditing."""

from straight_d23 import Smooth
from planner_a23 import front, clip


class Flow(Smooth):
    def assess(self, v, y, yaw, cars, tracks):
        best, value, scores, rear, block, enter = super().assess(
            v, y, yaw, cars, tracks
        )
        a = self.lane
        g, u = front(0, cars[a])
        # A few extra metres in a parallel queue are not a durable speed gain.
        if self.target == a and not self.recover:
            for k in (a - 1, a + 1):
                if not 0 <= k < len(cars):
                    continue
                gap, speed = front(0, cars[k])
                if g < 38 and abs(speed - u) < 0.45 and gap < g + 9:
                    value[k] = min(value[k], value[a])
                # Prefer an unoccupied lane over cutting back just ahead of a
                # vehicle when the two progress estimates are nearly equal.
                if any(-45 < d < 0 for d, _ in cars[k]) and any(
                    not cars[q] for q in (a - 1, a + 1) if 0 <= q < len(cars)
                ):
                    value[k] -= 0.4
        # A closing-speed estimate with bounded extrapolation gives time to
        # release drive torque while completing the latter part of the turn.
        self.lift = False
        if self.target != a and abs(y - self.centers[a]) > 1.9:
            for d, cy, w, lat, acc in tracks:
                if (
                    abs(cy - self.centers[self.target]) < 1.75
                    and acc < -2.5
                    and 0 < d < 50
                ):
                    final = max(0, w + 1.5 * acc)
                    if d - 5 - 1.35 * v < 4.5 * (v - final):
                        self.lift = True
        return best, value, scores, rear, block, enter

    def control(self, goal, v, cars, lanes, enter):
        if getattr(self, "lift", False):
            goal = min(goal, max(0, v - 0.65))
        before = self.pedal
        goal, urgent = super().control(goal, v, cars, lanes, enter)
        if self.target == self.lane and not self.recover and not urgent:
            g, u = front(0, cars[self.lane])
            if u < 1.5 and 1.0 < v and g < 20:
                decel = (v * v - u * u) / (2 * max(0.6, g - 4.1))
                if decel > 2.0:
                    self.pedal = min(
                        self.pedal, max(before - 0.055, -clip(decel / 7.3, 0, 0.45))
                    )
        return goal, urgent
