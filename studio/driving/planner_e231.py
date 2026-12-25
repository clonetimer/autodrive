"""E.1 retains the original E controller for reproducible comparisons.

Gate discretionary lane changes on the same downstream closing forecast
used for mandatory merges. The local collision and abort checks stay active.
"""

from planner_e23 import Unified


class Corridor(Unified):
    def preview_limit(self, s, d, v):
        # Start coasting sooner to accommodate the actuator's gradual
        # brake buildup. Keep the current arc active until its actual exit.
        return super().preview_limit(s, d, 1.5 * v)

    def rear_room(self, s, v, b, cars):
        # A passing car is not yet a usable slot when it has only just
        # cleared the ego centre. Requiring present clearance as well as
        # predicted clearance avoids a merge straight into emergency braking.
        if any(0 <= dx < 9.0 and u > v for dx, u in cars[b]):
            return False
        if self.road is not None:
            return super().rear_room(s, v, b, cars)
        # Legacy callers only provide a flat local coordinate frame. Here the
        # speed cap is constant and road station equals travelled distance.
        behind = [(dx, w) for dx, w in cars[b] if -60 < dx < 0]
        if not behind:
            return True
        path = 0.0
        for j in range(1, 61):
            v = min(v + 0.65, max(v - 1.0, self.desired))
            path += 0.5 * v
            if any(path - dx - 0.5 * j * w < 9 + max(0, w - v) for dx, w in behind):
                return False
        return True

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        a = self.lane
        # The mandatory branch in Unified already calls rear_room before
        # voting to merge. Only add a veto to the discretionary branch.
        if (
            not self.recover
            and self.target == a
            and not self.locked
            and not any(z["source"] == a for z in self.zones)
        ):
            for b in (a - 1, a + 1):
                if (
                    0 <= b < self.n
                    and b not in rear
                    and not self.rear_room(s, v, b, cars)
                ):
                    rear.add(b)
        previous = self.target
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
        if self.required and previous == a and self.target != a:
            # A gap may reopen at low speed. A fixed short path would be
            # traversed too quickly as the ego accelerates into the gap.
            end = next(z["end"] for z in self.zones if z["source"] == a)
            mid_speed = max(v, min(self.route_cap, v + 3.0))
            usable = end - s - max(12.0, 1.6 * mid_speed)
            self.length = max(self.length, min(4.12 * mid_speed, usable))
