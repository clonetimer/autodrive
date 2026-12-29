"""Studio entry policies. Use only road geometry and causal traffic estimates."""

from maneuver import runout
from planner_j23 import ShortPlanner as LocalPlanner
from planner_o23 import IntegratedPlanner


def braking_wave(v, slots):
    """Two decelerating leaders can close an apparently open receiving lane."""
    ahead = sorted(row for row in slots if row[0] > 0)
    if len(ahead) < 2:
        return False
    (x, u, acc), (y, w, decel) = ahead[:2]
    # Use the existing continuation horizon. Wait before committing to a
    # shrinking queue if both leaders are braking, even while the nearer
    # vehicle is still faster than ego. Never command braking from this cue.
    return (
        x < 6 + 4 * v
        and acc < -1.5
        and decel < -1.5
        and u > w
        and y - x - 5 - 2 * (u - w) < 1.5 * u
    )


class FinishPolicy:
    def voluntary_room(self, s, v):
        if not self.road:
            return True
        return self.road.route.get("finish", float("inf")) - s >= runout(v)


class ShortPlanner(FinishPolicy, LocalPlanner):
    """Local navigation and mandatory merges use the shared voluntary vote."""


class CorridorPlanner(FinishPolicy, IntegratedPlanner):
    def recent_recovery(self):
        # A completed hop changes the source lane and its follower. Release
        # the old slot reservation then, or after the original timeout.
        for frame, kind, *_ in reversed(self.events):
            if self.tick - frame >= 300 or kind == "complete":
                return False
            if kind == "recovered":
                return True
        return False

    def gap_plan(self, s, v, cars, b):
        cap, ready = super().gap_plan(s, v, cars, b)
        if (
            ready
            and self.neighbour == b
            and self.lane == self.target
            and not self.recover
            and self.deadline - s > max(230, 26 * v)
            # The navigation vote already forbids starting below 4.5 m/s.
            # In a departing queue, do not slow a launch for a lane change
            # that cannot be started yet.
            and v >= 4.5
            and braking_wave(v, self.slots(b))
        ):
            return min(cap, v), False
        return cap, ready
