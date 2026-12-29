"""Recognise competition from a boxed-in platoon before a voluntary pass."""

from planner_a23 import front


def lead_competition(a, b, v, cars):
    """Measured bumper gaps (m) and speeds (m/s), independent of traffic scripts."""
    # On an outer lane our leader has the same single passing option.
    if len(cars) < 3 or a not in (0, len(cars) - 1) or abs(b - a) != 1:
        return False
    gap, lead = front(0, cars[a])
    if not 0 < gap < 15 or abs(lead - v) > 0.6 or v < 5:
        return False
    # The faster follower can also seek this opening. Wait only if its
    # projected gap two seconds into the crossing is below 1.5 s of travel.
    if not any(
        -30 < dx < 0 and speed > v + 1 and -dx - 5 - 2 * (speed - v) < 1.5 * speed
        for dx, speed in cars[a]
    ):
        return False
    ahead, pace = front(gap + 5, cars[a])
    if not 0 < ahead < 14 or abs(pace - lead) > 0.6:
        return False
    # Is the adjacent driver clearing enough space for the leader to pass?
    opening, passing_speed = front(0, cars[b])
    room = opening - gap - 5
    relative = passing_speed - lead
    return relative > 2 and 10 < room < 20 and room + 1.5 * relative > ahead + 6


class EntryMixin:
    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        a = self.lane
        self.leader_contested = False
        if (
            self.target == a
            and not self.recover
            and not self.zones
            and not self.committed
            and not self.required
        ):
            for b in (a - 1, a + 1):
                if (
                    0 <= b < self.n
                    and value[b] > value[a] + 1
                    and lead_competition(a, b, v, cars)
                ):
                    # Reset only the discretionary advantage. Leave the
                    # navigation corridor and all continuation checks intact.
                    self.leader_contested = True
                    value[b] = value[a]
        return super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
