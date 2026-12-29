"""Predict recovery of space around a manoeuvre before acting (SI, 10 Hz)."""

from planner_a23 import front
from planner_j23 import RiskPlanner


class CooperativePlanner(RiskPlanner):
    coast_until = -1

    def contender_gain(self, target, x, u):
        # Estimate the benefit to a driver across the middle lane. This
        # affects only a speculative veto, never actual observed motion.
        gap, lead = front(0, target)
        return gap + 5 > x or lead > u + 1

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        # In a slow wave a follower can recover speed while ego is still
        # constrained by its own lead. Test this separately from the nominal
        # constant acceleration extrapolation before voting for an overtake.
        a = self.lane
        gap, lead = front(0, cars[a])
        if (
            self.target == a
            and not self.recover
            and not self.zones
            and gap < 3 + 1.8 * v
            and lead < v + 0.25
        ):
            for b in (a - 1, a + 1):
                if not 0 <= b < self.n:
                    continue
                for x, u, acc in self.slots(b):
                    if x >= 0:
                        continue
                    reserve = -x - 2 * max(0, u - v) - 1.5 * max(acc, 0)
                    if reserve < 22 and (
                        (u < 0.8 * self.desired and v - u < 2.0)
                        or (
                            u - v > 0.8
                            and lead < v
                            and any(
                                0 < dx < 25 and dv < -1 for dx, _, dv in self.slots(a)
                            )
                        )
                    ):
                        value[b] = min(value[b], value[a])
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)

    def gap_plan(self, s, v, cars, b):
        cap, ready = super().gap_plan(s, v, cars, b)
        if (
            ready
            or self.neighbour != b
            or self.target != self.lane
            or self.recover
            or self.goal != b
            or self.tick <= self.sweep_until
            or self.deadline - s < max(310, 30 * v)
        ):
            self.coast_until = -1
            return cap, ready
        # A gap widening at both ends can become usable without dropping
        # behind the entire queue. This never authorises lateral entry.
        front_gap, w = front(0, cars[b])
        back, u = max(((x, u) for x, u, _ in self.slots(b) if x < 0), default=(-500, 0))
        if (
            self.coast_until < 0
            and 0 < front_gap < 14
            and w >= v
            and back < -18
            and u < v
            and v >= 6
        ):
            self.coast_until = self.tick + 160
        if self.tick < self.coast_until:
            cap = max(cap, min(v, self.preview_limit(s, self.centers[self.lane], v)))
        return cap, ready

    def release_preview(self, v):
        return True

    def control(self, goal, v, cars, lanes, enter):
        # Stop extending an adjacent queue's advance-braking pulse once
        # lateral motion has ceased and the leader has a stopping reserve.
        # All measured incursion, follow, emergency and hold controls follow.
        a = self.lane
        gap, u = front(0, cars[a])
        if (
            self.preview
            and self.target == a
            and not self.recover
            and not self.required
            and not self.switches
            and a not in enter
            and 0.2 < v < 3.8
            and u < 1
            and self.release_preview(v)
            and max(5.5, 3 + v * v / 4) < gap < 12
            and not any(
                0 < x < 20 and abs(lat) > 0.09 for x, _, _, lat, _ in self.tracks
            )
        ):
            self.preview = 0
        return super().control(goal, v, cars, lanes, enter)
