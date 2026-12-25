"""Low-speed maneuver planning on the R2.3-C straight-road interface.

All limits are simulation parameters at a 0.1 s control period. Traffic
identities use the fixed observation order required by the parent planner.
"""

from math import atan

from planner_a23 import clip, front, profile
from planner_c23 import Cruise


class Smooth(Cruise):
    def __init__(self, lane, centers, desired=9.0, locked=False):
        super().__init__(lane, centers, desired, locked)
        self.crawl = False
        self.braking_memory = {}
        self.reserve = 0.0
        self.started = False

    def assess(self, v, y, yaw, cars, tracks):
        # Remember measured hard deceleration for 8 s. Reserve room for
        # a subsequent turn if the new leader is settling into a crawl.
        self.reserve = 0.0
        for j, (d, cy, u, _, acc) in enumerate(tracks):
            if acc < -2:
                self.braking_memory[j] = 80
            elif self.braking_memory.get(j, 0):
                self.braking_memory[j] -= 1
            if (
                self.braking_memory.get(j, 0)
                and abs(cy - self.centers[self.target]) < 1.8
                and 0 < d < 45
            ):
                # Taper for a quick recovery or a full stop.
                weight = clip(min((4 - u) / 2, (u + 0.2 * acc - 0.2) * 1.6), 0, 1)
                self.reserve = max(self.reserve, 4.5 * weight)
        active = self.preview
        result = super().assess(v, y, yaw, cars, tracks)
        # Interpolate from comfort to the original fastest pre-braking rate.
        if not active and self.preview and self.preview_rate < 0.080:
            self.preview_rate = min(
                self.preview_rate, max(0.060, 2 * self.preview_rate - 0.080)
            )
        return result

    def decide(self, i, x, y, yaw, v, cars, best, value, rear, block, enter):
        old_target = self.target
        super().decide(i, x, y, yaw, v, cars, best, value, rear, block, enter)
        if self.target == self.lane or self.recover:
            self.crawl = False
        elif old_target != self.target:
            # Keep all original availability checks and event timings. Only
            # shorten the path after acceptance, never extend it into the gap.
            length = clip(2.5 + 4.5 * v, 12.5, 17)
            gap, u = front(0, cars[self.lane])
            stopped = u < 0.5 and 3 < v < 6 and gap < 20
            if stopped:
                # Allow the higher entry speed before a stationary obstacle.
                length = max(15.0, 2.85 * v)
            self.crawl = length < self.length and (v < 3.2 or stopped)
            if self.crawl:
                self.length = length

    def track(self, i, x, y, yaw, v):
        last = self.steer
        lanes, ref = super().track(i, x, y, yaw, v)
        if self.crawl and self.target != self.lane and not self.recover:
            # Same centerline reference, settle test and occupied lanes. Reduce
            # feedforward on short segments and correct the measured position.
            t = clip((x - self.start) / self.length, 0, 1)
            delta = self.centers[self.target] - self.origin
            _, p, q = profile(t)
            dy = delta * p / self.length
            ddy = delta * q / self.length**2
            blend = clip(max((self.length - 12.5) / 4.5, v - 2.5), 0, 1)
            k = (1.33 + 0.43 * blend) * (
                1 - (0.35 + 0.15 * blend) * clip((t - 0.7) / 0.25, 0, 1)
            )
            desired = (
                atan(k * ddy / (1 + dy * dy) ** 1.5)
                + (1.20 - 0.12 * blend) * (atan(dy) - yaw)
                + (0.37 - 0.16 * blend) * (ref - y)
            ) / 0.7
            rate = 0.045 + 0.01 * clip(v - 2.8, 0, 1)
            self.steer = clip(clip(desired, -0.45, 0.45), last - rate, last + rate)
        return lanes, ref

    def control(self, goal, v, cars, lanes, enter):
        last = self.pedal
        if (
            self.reserve
            and self.target == self.lane
            and not self.locked
            and not self.recover
        ):
            gap, u = front(0, cars[self.lane])
            if u < 4 and any(
                front(0, cars[k])[1] > u + 0.2
                for k in (self.lane - 1, self.lane + 1)
                if 0 <= k < self.n
            ):
                goal = min(goal, max(u, u + 0.46 * (gap - 3 - self.reserve - 1.35 * v)))
        # The parent still enforces both lanes' limits and emergency braking.
        goal, emergency = super().control(goal, v, cars, lanes, enter)
        if not emergency and v > 0.8:
            # At neutral the simulator changes between engine drag and brake
            # force. Ramp both sides of the transition only outside emergencies.
            if (
                self.pedal == 0
                and not self.reserve
                and last > 0.021
                and not enter
                and not self.preview
                and all(front(0, cars[k])[0] > 3 + 2.5 * v for k in lanes)
            ):
                self.pedal = max(0.004, last - 0.045)
            if (
                -0.01 < self.pedal < 0
                and last == 0
                and v > 1
                and not self.preview
                and not enter
            ):
                self.pedal = -0.01
            if self.pedal > 0.017 and last == 0 and self.started and v > 1:
                self.pedal = 0.017
        self.started = True
        return goal, emergency
