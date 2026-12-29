"""Navigation on dense three-lane corridors, simulation only."""

from maneuver import runout
from planner_f23 import position
from planner_h23 import InteractionPlanner


class CorridorPlanner(InteractionPlanner):
    committed = False
    missed = False

    def preparation(self, v, count):
        # Reserve time for one rejected slot per lane. Predict the occupancy
        # of each downstream lane at the nominal end of its transition.
        direction = 1 if self.goal > self.lane else -1
        distance = 360.0
        for step in range(1, count + 1):
            lane = self.lane + direction * step
            horizon = 4.5 * step
            occupied = any(
                abs(position(*vehicle, horizon)[0] - v * horizon) < 14
                for vehicle in self.slots(lane)
            )
            distance += max(230, v * 25) + (130 if occupied else 0)
        return distance

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        if self.goal is not None and not self.zones:
            count = abs(self.goal - self.lane)
            left = self.deadline - s
            idle = self.target == self.lane and not self.recover
            if idle and left < max(50, 6 * v) and count:
                # A mandatory move cannot be completed in the distance left.
                # Hold the present lane without moving the scored deadline.
                self.missed = True
            if idle and self.missed:
                block.update(range(self.n))
                self.neighbour = self.nav_cap = None
                self.safe_ticks = 0
                self.wait = None
                self.guided = False
                return
            if idle and left < self.preparation(v, count):
                self.committed = True
            if self.committed:
                # Keep guidance active between hops, even if a slot opens or
                # the speed drops. The parent still checks each actual gap.
                self.navigation_reserve = max(180, left)
            if idle and left <= runout(v) + 360 + (count + 1) * (
                max(230, 25 * v) + 130
            ):
                for lane in (self.lane - 1, self.lane + 1):
                    if 0 <= lane < self.n and abs(self.goal - lane) > count:
                        block.add(lane)
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
