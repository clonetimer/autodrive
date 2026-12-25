"""Flat-input compatibility for callers without a road map.

On a straight with constant speed cap the projected ego speed never falls
below min(current, desired). A nonclosing rear track meeting the existing
entry-gap condition at that speed cannot get closer in this extrapolation.
Keep all tracks in the normal trajectory, safety, abort and following checks.
"""

from planner_e231 import Corridor


class FlatInput(Corridor):
    def rear_room(self, s, v, b, cars):
        if self.road is not None:
            return super().rear_room(s, v, b, cars)
        forecast = list(cars)
        forecast[b] = [
            (dx, u)
            for dx, u in cars[b]
            if not (dx <= -5 - max(3, u) and u <= min(v, self.desired))
        ]
        return super().rear_room(s, v, b, forecast)
