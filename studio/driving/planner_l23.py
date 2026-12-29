"""Multi-horizon planning in measured road coordinates (SI, 10 Hz)."""

from joint_l23 import choose
from planner_a23 import clip, front
from planner_k23 import CooperativePlanner
from stop_l23 import StoppingMixin


def closing_risk(dx, u, acc, v):
    """Will this closing follower reach the continuation veto during entry?"""
    if not (-45 < dx < 0 and u > v + 0.7 and acc > 1):
        return False
    acc = min(2.5, acc)
    for t in (0.5, 1.0, 1.5):
        separation = -dx - (u - v) * t - 0.5 * acc * t**2
        if separation < 8 + 4 * (u + acc * t - v) + 6 * acc:
            return True
    return False


class PredictivePlanner(StoppingMixin, CooperativePlanner):
    response = 0.55
    leader_id = None
    rising = 0
    assistance = 0

    def contested(self, b, v, cars, s):
        a = self.lane
        for intent, (dx, *_) in zip(self.intents, self.tracks):
            if (
                -20 < dx < 0
                and intent.lane == a
                and intent.destination == b
                and intent.evidence >= 0.2
                and abs(intent.lateral) > 0.1
            ):
                return True
        # In a clearing wave a close follower may race for the same slot.
        # When route distance permits, let the leading car open it first.
        gap, speed = front(0, cars[b])
        if (
            self.goal is not None
            and self.deadline - s > 320
            and v < 7
            and gap < 12
            and speed > v + 2
            and front(0, cars[a])[0] > 25
            and any(-16 < dx < 0 and u > v - 1.5 for dx, u in cars[a])
        ):
            return True
        return any(closing_risk(x, u, acc, v) for x, u, acc in self.slots(b))

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        a = self.lane
        options = {}
        if not self.recover and not self.zones and v > 0.7:
            # Re-evaluate rolling speed plans throughout a voluntary crossing.
            # Route guidance continues to use its own slot-matching controller.
            idle = self.target == a
            source = self.slots(a)
            keep = None
            for b in (a - 1, a + 1):
                if not 0 <= b < self.n or b in rear | block | enter:
                    continue
                if idle and self.contested(b, v, cars, s):
                    block.add(b)
                    continue
                if idle:
                    if (
                        self.committed
                        or i < self.cool
                        or self.locked
                        or value[b] <= value[a] + 1
                        or a in enter
                    ):
                        continue
                elif b != self.target or self.guided:
                    continue
                cap = min(
                    best[b][1], self.limit, self.preview_limit(s, self.centers[b], v)
                )
                candidate = choose(v, cap, source, self.slots(b))
                if candidate is None:
                    # Do not initiate an optional pass. Once committed,
                    # preserve all of the standard continuation and abort logic.
                    if idle:
                        value[b] = min(value[b], value[a])
                    continue
                options[b] = candidate
                if idle:
                    if keep is None:
                        keep = choose(
                            v, min(self.limit, best[a][1]), source, source, False
                        )
                    if keep:
                        benefit = candidate.utility - keep.utility
                        value[b] += clip(0.35 * benefit, -3, 3)
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
        b = self.target
        if b in options and b != a and not self.guided and not self.recover:
            score, cap, gap = best[b]
            best[b] = score, min(cap, options[b].cap), gap

    def control(self, goal, v, cars, lanes, enter):
        # Confirm the same accelerating leader over three observations.
        # This term can only track a positive, already limited ACC command.
        self.assistance = 0
        a = self.lane
        g, u = front(0, cars[a])
        if (
            self.target == a
            and not self.recover
            and not self.required
            and not self.held
            and not self.zones
            and self.nav_cap is None
            and not self.switches
            and a not in enter
            and not self.preview
            and self.tick > max(self.sweep_until, self.hard_until, self.launch_until)
            and not self.prebrake
            and 5 < v < self.limit
            and v < u
            and 2 + 1.25 * v < g < 26
        ):
            for j, (x, y, w, lat, acc) in enumerate(self.tracks):
                if (
                    abs(x - g - 5) < 0.01
                    and abs(y - self.centers[a]) < 1.6
                    and abs(lat) < 0.15
                    and acc > 0.25
                ):
                    self.rising = self.rising + 1 if self.leader_id == j else 1
                    self.leader_id = j
                    if self.rising >= 3:
                        self.assistance = self.response * min(1.6, acc)
                    break
            else:
                self.rising = 0
        else:
            self.rising = 0
        return super().control(goal, v, cars, lanes, enter)

    def acceleration(self, goal, v):
        base = super().acceleration(goal, v)
        if base > 0 and self.assistance:
            return min(1.7, base + self.assistance, 2.4 * (goal - v))
        return base
