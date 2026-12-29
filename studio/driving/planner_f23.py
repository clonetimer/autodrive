"""Road-frame interaction extension to E.1.

All inputs are map, optional destination constraint and available observations.
No actor schedules, case parameters or future ground truth enter the planner.
"""

from flat_e231 import FlatInput
from planner_a23 import clip, front, speed_limit


def position(dx, speed, acc, t):
    """Constant acceleration for one second, then coast without reversing."""
    acc = clip(acc, -5, 2)
    h = min(t, 1.0, -speed / acc if acc < 0 else t)
    u = max(0.0, speed + h * acc)
    return dx + h * (speed + 0.5 * h * acc) + (t - h) * u, u


def opening(v, cap, current, forecast):
    """Evaluate a gap jointly with the acceleration required to enter it.

    Return signed minimum clearance and final progress. An actor switching
    from behind to ahead (or vice versa) during the maneuver is a conflict.
    """
    distance = 0.0
    slack = 100.0
    for k in range(1, 10):
        t = k * 0.5
        target = cap
        for dx, u in current:
            if dx > 0 and k <= 6:
                target = min(target, speed_limit(v, dx + u * t - distance - 5, u))
        for dx, w, acc in forecast:
            if dx > 0:
                ahead, u = position(dx, w, acc, t)
                target = min(target, speed_limit(v, ahead - distance - 5, u))
        v = max(0, v + clip(0.65 * (target - v), -1.45, 0.75))
        distance += v * 0.5
        for dx, w, acc in forecast:
            p, u = position(dx, w, acc, t)
            if dx >= 0:
                reserve = p - distance - 5 - max(3.0, 0.65 * v) - 1.3 * max(0, v - u)
            else:
                reserve = distance - p - 5 - max(3.5, 0.68 * u) - 1.6 * max(0, u - v)
            slack = min(slack, reserve)
    return slack, distance


class TrafficPlanner(FlatInput):
    navigation_reserve = 0.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        route = self.road.route if self.road else {}
        self.goal = route.get("goal_lane")
        self.deadline = route.get("goal_s")
        if self.goal is not None and (
            not 0 <= self.goal < self.n or self.deadline is None
        ):
            raise ValueError("A valid destination and station are required")
        self.launch_until = -1
        self.held = False
        self.sweep_until = -1
        self.leaving_queue = False
        self.guided = False
        self.advice = ["clear", None, None, None]
        self.nav_cap = None
        self.neighbour = None
        self.flags = None
        self.switches = []
        self.safe_ticks = 0

    def slots(self, b):
        return [
            (dx, u, a)
            for dx, d, u, lat, a in self.tracks
            if -65 < dx < 70
            and (
                abs(d - self.centers[b]) < 1.9
                or (
                    abs(d - self.centers[b]) < 3.4
                    and abs(d + lat * 1.1 - self.centers[b]) < 1.9
                )
            )
        ]

    def assess(self, v, y, yaw, cars, tracks):
        self.tracks = tracks
        self.switches = []
        # Pre-occupy the swept corridor before nearest-lane classification
        # changes, considering simultaneous entries from both sides.
        for dx, d, u, lat, acc in tracks:
            if not -40 < dx < 50 or abs(lat) < 0.36:
                continue
            for k, c in enumerate(self.centers):
                if 1.7 < abs(c - d) < 3.32 and abs(c - (d + lat * 1.3)) < 1.95:
                    self.switches.append((k, dx, u, acc))
        result = super().assess(v, y, yaw, cars, tracks)
        best, value, scores, rear, block, enter = result
        for k, dx, u, acc in self.switches:
            enter.add(k)
            if self.road and k == self.lane and 0 < dx < 50:
                self.sweep_until = self.tick + 60
            if dx > 0 and (dx, u) not in cars[k]:
                cars[k].append((dx, u))
        return result

    def gap_plan(self, s, v, cars, b):
        tracks = self.slots(b)
        limit = self.preview_limit(s, self.centers[b], v)
        options = []
        for cap in (limit, min(limit, v), max(2, v - 1.6), max(2, v - 3.2)):
            slack, dist = opening(v, cap, cars[self.lane], tracks)
            if slack >= 0:
                options.append((dist + 0.6 * min(6, slack), cap, slack))
        if options and all(abs(dx) > 8 for dx, u, a in tracks):
            return max(options)[1], True
        # Select a reachable gap between pairs of predicted vehicles.
        # Candidates behind a closing vehicle and in front of it coexist.
        horizon = 4.5
        predicted = sorted(position(dx, u, a, horizon) for dx, u, a in tracks)
        # Intersect each opening with the travel envelope attainable by
        # bounded commands on the current lane, including the road speed cap.
        low_v = high_v = v
        lower = upper = 0.0
        for j in range(1, 10):
            low_v = max(min(v, 2.6), low_v - 1.0)
            high_v = min(high_v + 0.75, max(limit, high_v - 1.0))
            lower += low_v * 0.5
            upper += high_v * 0.5
        for dx, speed in cars[self.lane]:
            if dx > 0:
                upper = min(upper, dx + speed * horizon - 8.0)
        candidates = []
        points = [(-150.0, 0.0)] + predicted + [(200.0, limit)]
        for (back, w), (lead, u) in zip(points, points[1:]):
            low = max(lower, back + 6 + max(3, 0.85 * w))
            high = min(upper, lead - 6 - max(3, 0.8 * v))
            if low > high:
                continue
            x = clip(v * horizon, low, high)
            target = clip(v + 1.45 * (x - v * horizon) / horizon, 2.6, limit)
            cost = abs(x - v * horizon) + 0.8 * max(0, v - u) + 0.3 * max(0, w - v)
            candidates.append((cost, target))
        return (min(candidates)[1] if candidates else max(2.5, v - 1.6)), False

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        a = self.lane
        self.nav_cap = None
        self.neighbour = None
        self.leaving_queue = i < self.launch_until or (
            self.launch_until > 0
            and i < self.launch_until + 35
            and v < 7.8
            and self.pedal > 0.20
        )
        moving = self.target != a or self.recover
        constrained = any(z["source"] == a for z in self.zones)
        if not moving:
            self.guided = False
        elif self.guided and self.target != a and not self.recover:
            # Keep matching the slot during the lateral transition.
            # A smaller travel benefit alone does not invalidate a required
            # maneuver. Collision, incursion and abort conditions still apply.
            b = self.target
            cap, ready = self.gap_plan(s, v, cars, b)
            if ready:
                self.nav_cap = cap
                score, limit, slack = best[b]
                best[b] = (max(score, best[a][0]), limit, slack)
        if self.goal is not None and not constrained and not moving:
            left = self.deadline - s - self.navigation_reserve
            count = abs(self.goal - a)
            if count == 0 and left < max(245, 26 * v):
                block.update(range(self.n))
            elif count and left < max(230, 26 * v) + 118 * (count - 1):
                b = a + (1 if self.goal > a else -1)
                self.neighbour = b
                cap, ready = self.gap_plan(s, v, cars, b)
                self.nav_cap = cap
                self.required = False
                self.wait = "prepare"
                self.votes = 0
                g, u = front(0, cars[a])
                eligible = (
                    ready
                    and v >= 4.5
                    and not self.leaving_queue
                    and self.tick > self.sweep_until
                    and b not in block | enter
                    and a not in enter
                    and i >= self.cool
                    and g > 5 + 2.5 * max(0, v - u)
                    and abs(d - self.centers[a]) < 0.3
                )
                self.safe_ticks = self.safe_ticks + 1 if eligible else 0
                if self.safe_ticks >= 4:
                    self.start = s
                    self.target = self.other = b
                    self.origin = self.centers[a]
                    self.length = max(22.0, 4.0 * max(v, min(v + 2.6, cap)))
                    self.slope = 0.0
                    self.stable = self.safe_ticks = 0
                    self.crawl = False
                    self.guided = True
                    self.wait = None
                    self.events.append([i, "start", a, b, 0.0])
                return
            # Reject an elective move if it consumes the remaining distance
            # required to come back to the route.
            for b in (a - 1, a + 1):
                if (
                    0 <= b < self.n
                    and abs(b - self.goal) > count
                    and left < 82 * (count + 2)
                ):
                    block.add(b)
        self.safe_ticks = 0
        if not moving and not constrained:
            g, u = front(0, cars[a])
            if (
                self.held
                or self.leaving_queue
                or i <= self.sweep_until
                or (self.road and v < 3.5 and g < 10 and u > v)
            ):
                block.update(range(self.n))
            # One-sided checks can each pass while a decelerating leader
            # and a fast follower pinch off the same gap halfway across.
            if self.road:
                for b in (a - 1, a + 1):
                    if (
                        0 <= b < self.n
                        and b not in rear | enter | block
                        and value[b] > value[a]
                    ):
                        group = self.slots(b)
                        if (
                            any(x < 0 for x, _, _ in group)
                            and any(x > 0 for x, _, _ in group)
                            and not self.gap_plan(s, v, cars, b)[1]
                        ):
                            block.add(b)
            if self.switches:
                for k, dx, w, acc in self.switches:
                    if k == a and 0 < dx < 45:
                        block.update(range(self.n))
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
        if (
            self.road
            and not moving
            and not constrained
            and self.target != a
            and not self.recover
            and self.pedal > 0.15
        ):
            # Reserve enough space for the predicted rise in speed halfway
            # through a lateral manoeuvre, including post-queue acceleration.
            g, w = front(0, cars[a])
            available = (g - 3) / (0.76 * max(0.05, 1 - w / max(0.1, v)))
            speed = min(self.limit, v + 3.0)
            self.length = max(self.length, min(available, 4.10 * speed))

    def control(self, goal, v, cars, lanes, enter):
        if self.nav_cap is not None:
            goal = self.nav_cap
        preempt = False
        # A first incursion increases exposure to a second. If closing
        # on an adjacent car, stop consuming its lead during this window.
        if (
            self.tick <= self.sweep_until
            and not self.required
            and self.target == self.lane
        ):
            for dx, d, u, lat, acc in self.tracks:
                if (
                    1.9 < abs(d - self.centers[self.lane]) < 3.8
                    and 0 < dx < 22
                    and u < v
                ):
                    guarded = max(u, u + 0.4 * (dx - 12 - 0.5 * v))
                    if guarded < goal:
                        goal = guarded
                        preempt = True
        old = self.pedal
        g, u = min((front(0, cars[k]) for k in lanes), default=(500, 12))
        goal, emergency = super().control(goal, v, cars, lanes, enter)
        self.flags = "yield" if preempt else None
        if not self.road or self.required:
            return goal, emergency
        # Measured intruders can brake while crossing. Account for the
        # driver's finite response before the other car crosses the line.
        for k, dx, w, acc in self.switches:
            if k in lanes and dx > 0:
                self.flags = "cutin"
                clearance = dx - 5
                future = position(dx, w, acc, 0.9)[0] - 0.9 * v - 5
                if min(clearance, future) < 3 + 0.45 * v and w < v:
                    self.pedal = min(self.pedal, max(old - 0.12, -0.4))
        # A short front/rear gap leaves little room for a late brake.
        # Apply the stopping envelope early, without reducing emergency
        # braking if the immediate leader has already triggered it.
        for dx, off, w, lat, acc in self.tracks:
            if not (
                0 < dx < 25
                and acc < -3.1
                and w < v
                and v > 2.5
                and abs(off - self.centers[self.lane]) < 1.85
            ):
                continue
            follower = any(
                -32 < r < 0 and speed > v - 0.8 for r, speed in cars[self.lane]
            )
            delay = 0.48 if follower else 0.30
            available = max(1.0, dx - 9 + w * w / 12 - delay * v)
            demand = v * v / (2 * available)
            if demand > 1.6:
                self.pedal = min(
                    self.pedal, max(old - 0.082, -clip(demand / 10, 0, 0.46))
                )
                self.flags = "brake"
        if self.held and (u > 0.38 or g > 9):
            self.held = False
            self.launch_until = self.tick + 32
        if (
            u < 0.36
            and g < 8.0
            and v < 3.4
            and self.target == self.lane
            and not self.recover
        ):
            # Stop the exponential crawl of the ordinary speed controller.
            # Never loosen the upstream emergency brake.
            self.pedal = min(self.pedal, max(old - 0.065, -clip(0.11 * v, 0.063, 0.3)))
            goal = 0.0
            if v < 0.2:
                self.held = True
        if self.held:
            self.flags = "hold"
            goal = 0.0
            self.pedal = min(self.pedal, -0.06)
        elif self.tick < self.launch_until:
            self.flags = "launch"
        return goal, emergency

    def step(self, i, s, d, yaw, v, cars):
        self.tick = i
        act, ref, goal = super().step(i, s, d, yaw, v, cars)
        b = self.neighbour if self.neighbour is not None else self.target
        gap, _ = front(0, cars[b])
        rear = min((-dx - 5 for dx, w in cars[b] if dx < 0), default=None)
        if self.flags in ("hold", "launch"):
            self.phase = self.flags
        signal = self.flags or (
            "abort"
            if self.recover
            else "nav"
            if self.guided
            else "gap"
            if self.neighbour is not None
            else "lane"
            if self.target != self.lane
            else "brake"
            if self.pedal < -0.14
            else "clear"
        )
        self.advice = [signal, b, None if gap >= 500 else gap, rear]
        return act, ref, goal
