"""Require stable advantage before discretionary changes in heavy traffic."""

from maneuver import runout
from planner_a23 import front
from planner_g23 import IntentPlanner


class InteractionPlanner(IntentPlanner):
    # Look for a second opening if the first one closes in a dense group.
    # The actual destination and its deadline remain fixed.
    navigation_reserve = 180.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.persistence = [0] * self.n
        self.rest_until = -1

    def enough_runout(self, s, v, destination, cars):
        return self.road.route.get("finish", float("inf")) - s >= runout(v)

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        lane = self.lane
        # Never hold back a route-required move or interfere with an abort.
        if self.target == lane and not self.recover and self.road and not self.zones:
            # Require time for the full transition and recovery before the
            # end of the drivable corridor. Route guidance is independent.
            g, u = front(0, cars[lane])
            for b in (lane - 1, lane + 1):
                if not 0 <= b < self.n:
                    continue
                gap, w = front(0, cars[b])
                # A few metres of stagger in parallel queues do not give
                # a sustainable advantage. Require room beyond the merge.
                room = gap >= max(32, g + 10) or (gap >= 22 and w >= u + 1.4)
                steady = (
                    b not in rear | enter | block
                    and lane not in enter
                    and value[b] > value[lane] + 4
                    and self.enough_runout(s, v, b, cars)
                    and room
                    and best[b][2] > 1.5
                )
                self.persistence[b] = self.persistence[b] + 1 if steady else 0
                if self.persistence[b] < 12 or i < self.rest_until:
                    value[b] = min(value[lane], value[b])
        else:
            self.persistence = [0] * self.n
        moving = self.target != lane
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
        if moving and self.recover:
            self.rest_until = i + 80
