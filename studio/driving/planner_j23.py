"""Simulated dense-traffic risk checks before initiating a lane transition."""

from planner_a23 import clip, front
from planner_g23 import IntentPlanner
from planner_i23 import CorridorPlanner


class RiskChecks:
    def predict(self, v):
        tracks = super().predict(v)
        # The road adapter snaps offsets within 25 cm to the lane centre.
        # On entry into that band a one-frame 25 cm jump can masquerade as
        # a second lane change. Use measured position/velocity on that frame.
        for j, (dx, cy, u, lat, acc) in enumerate(tracks):
            if j >= len(self.prev) or j >= len(self.previous_offsets):
                continue
            prev = self.prev[j][1]
            offset = self.previous_offsets[j][1]
            if (
                cy in self.centers
                and 0.25 <= abs(prev - cy) < 1.0
                and 0 < abs(offset - cy) < 0.25
                and (offset - cy) * (prev - cy) > 0
            ):
                tracks[j] = (dx, offset, u, clip((offset - prev) * 10, -2, 2), acc)
        return tracks

    def contender_gain(self, target, x, u):
        # The J baseline assumes an adjacent driver blocked by its
        # leader may want to move, regardless of receiving-lane flow.
        return True

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        a = self.lane
        if not self.recover and self.target == a and not self.zones:
            # Apply the continuing-manoeuvre veto before voting for entry.
            # Allow room for a follower to accelerate while ego is still
            # constrained by the source lane. Never suppress an abort.
            for b in (a - 1, a + 1):
                if not 0 <= b < self.n:
                    continue
                if b in rear or best[b][2] < 2:
                    block.add(b)
                # An open centre lane can attract both outside drivers.
                # When a slower car in the far lane also has a nearby lead,
                # don't chase the same space for a discretionary overtake.
                far = 2 * b - a
                if 0 <= far < self.n:
                    other, speed = front(0, cars[far])
                    if (
                        -3 < other < 9
                        and speed < v + 1
                        and any(
                            5 < x - other - 5 < 26
                            and u < speed + 1
                            and self.contender_gain(cars[b], x, u)
                            for x, u in cars[far]
                        )
                    ):
                        value[b] = min(value[b], value[a])
                # Let an intruder settle before treating the pocket behind
                # it as usable, including during route-required preparation.
                if any(
                    abs(x) < 19
                    and 0.4 < abs(off - self.centers[b]) < 1.75
                    and (off - self.centers[b]) * lat < -0.18
                    for x, off, _, lat, _ in self.tracks
                ):
                    block.add(b)
                for dx, u, acc in self.slots(b):
                    if dx < 0:
                        closing = max(0, u - v)
                        margin = -dx - 2.0 * closing - 1.5 * max(acc, 0)
                        if margin < 13.5:
                            block.add(b)
                        if margin < 17 or (acc > 1 and -dx < 28):
                            value[b] = min(value[b], value[a])
                    if 0 <= dx < 12 or (0 <= dx < 18 and u < v + 0.25):
                        block.add(b)
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)

    def control(self, goal, v, cars, lanes, enter):
        # When boxed in by two leaders, don't accelerate into an adjacent
        # vehicle's short lateral overlap before its yaw becomes observable.
        a = self.lane
        if (
            self.target == a
            and not self.recover
            and not self.required
            and 0 < a < self.n - 1
            and v > 4
            and front(0, cars[a])[0] > 25
        ):
            left = front(0, cars[a - 1])
            right = front(0, cars[a + 1])
            near, far = sorted([left, right])
            gap, speed = near
            if (
                0 < gap < 8
                and far[0] < 32
                and 0.5 * v < speed < v
                and gap - (v - speed) * 1.5 < 5
            ):
                goal = min(goal, v + 0.12)
        return super().control(goal, v, cars, lanes, enter)


class RiskPlanner(RiskChecks, CorridorPlanner):
    """Long roads with advance routing."""


class ShortPlanner(RiskChecks, IntentPlanner):
    """Short Studio routes retain the original local navigation horizon."""
