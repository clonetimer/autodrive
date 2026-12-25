"""Lateral comfort control for distance-parameterized changes in the road frame."""

from math import atan

from planner_a23 import clip, front, profile
from straight_d231 import Flow


class Relief(Flow):
    """Smooth the tracking transient without modifying the gap and vote checks.

    Inputs x/y/yaw are road station, lateral offset and road-relative heading.
    The outer controller is responsible for road curvature compensation.
    """

    def decide(self, i, x, y, yaw, v, cars, best, value, rear, block, enter):
        prior = self.target
        super().decide(i, x, y, yaw, v, cars, best, value, rear, block, enter)
        if self.target != prior:
            if self.recover:
                self.length = max(11.0, 3.5 * v)
            elif not self.crawl:
                # Use the original gap bound unchanged. Only take extra
                # settling distance when forward closure permits it.
                gap, u = front(0, cars[self.lane])
                space = (gap - 3) / (0.76 * max(0.05, 1 - u / max(v, 0.1)))
                self.length = min(space, max(self.length, 3.76 * v))

    def track(self, i, x, y, yaw, v):
        prev = self.steer
        # Keep primary lane occupancy, abort, completion, and crawl behavior.
        lanes, ref = super().track(i, x, y, yaw, v)
        if not self.crawl and (self.recover or self.target != self.lane):
            L = self.length
            t = clip((x - self.start) / L, 0, 1)
            h = self.centers[self.target] - self.origin
            p = profile(t)[1]
            dy = h * p / L + self.slope * (1 - 18 * t**2 + 32 * t**3 - 15 * t**4)
            # Feedback uses current heading and position, but preview the
            # second derivative for steering lag. Reversal takes longer.
            t = clip(t + (0.18 if self.recover else 0.09) * v / L, 0, 1)
            q = profile(t)[2]
            ddy = h * q / L**2 + self.slope * (-36 * t + 96 * t * t - 60 * t**3) / L
            blend = clip((v - 3) / 3, 0, 1)
            k = 1.76 + 0.26 * blend
            k *= 1 - 0.5 * clip((t - 0.7) / 0.25, 0, 1)
            target = (
                atan(k * ddy / (1 + dy * dy) ** 1.5)
                + (1.03 - 0.14 * blend) * (atan(dy) - yaw)
                + (0.19 - 0.035 * blend) * (ref - y)
            ) / 0.7
            rate = 0.078 if self.recover else 0.045
            self.steer = clip(clip(target, -0.45, 0.45), prev - rate, prev + rate)
        return lanes, ref
