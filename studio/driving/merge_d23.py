"""Road alignment and merging guidance from the D controller."""
from math import atan, tan, sqrt
from bisect import bisect_right
from planner_c23 import Cruise
from planner_a23 import clip, speed_limit


class Guidance(Cruise):
    def __init__(self, centers, route):
        super().__init__(route["source"], centers)
        self.route = route
        self.xs = [p[0] for p in route["line"]]
        self.state = "approach"
        self.chosen = None
        self.last_obs = []

    def ordinate(self, x):
        i = max(1, min(bisect_right(self.xs, x), len(self.xs) - 1))
        (x0, y0), (x1, y1) = self.route["line"][i - 1 : i + 1]
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0)

    def guide(self, x, y, yaw, v):
        # Preview the curvature change while following the physical on-ramp.
        ref = self.ordinate(x)
        h = 1.5
        c = x + 0.16 * v
        k = (self.ordinate(c + h) + self.ordinate(c - h) - 2 * self.ordinate(c)) / h**2
        theta = atan((self.ordinate(x + h) - self.ordinate(x - h)) / (2 * h))
        raw = (atan(2.15 * k) + 1.1 * (theta - yaw) + 0.21 * (ref - y)) / 0.7
        self.steer = clip(
            clip(raw, -0.42, 0.42), self.steer - 0.055, self.steer + 0.055
        )
        return ref

    def gaps(self, v, traffic):
        """Compare velocity profiles over the full projected overlap interval."""
        feasible = []
        for cap in (self.desired, min(v, 9.0), max(3.0, v - 1.6), max(3.0, v - 3.2)):
            s = 0.0
            speed = v
            slack = 100.0
            for tick in range(1, 23):
                t = tick * 0.25
                goal = cap
                for d, u in traffic:
                    if d >= 0:
                        goal = min(goal, speed_limit(speed, d + t * u - s - 5, u))
                speed = max(0.0, speed + clip(1.3 * (goal - speed), -2.1, 1.5) * 0.25)
                s += speed * 0.25
                for d, u in traffic:
                    gap = d + u * t - s
                    if d >= 0:
                        margin = (
                            gap - 5 - max(3.5, 0.82 * speed) - 1.1 * max(0, speed - u)
                        )
                    else:
                        margin = -gap - 5 - max(4.0, 0.92 * u) - 1.3 * max(0, u - speed)
                    if t >= 0.75:
                        slack = min(slack, margin)
            if slack >= 0:
                feasible.append((s + min(slack, 5) * 0.2, cap))
        if not feasible:
            return None
        return max(feasible)[1]

    def command(self, i, x, y, yaw, v, obs):
        r = self.route
        a, b = r["source"], r["target"]
        left = r["end"] - x
        cars = [[] for _ in self.centers]
        for d, cy, u in obs:
            k = min(range(len(cars)), key=lambda j: abs(cy - self.centers[j]))
            cars[k].append((d, u))
        traffic = cars[b]
        goal = self.desired
        # A rear vehicle may accelerate once a slot has been accepted.
        # Only retreat when still near the source lane and that lane is free.
        if self.lane == a and self.target == b and abs(y - self.centers[a]) < 1.35:
            critical = False
            for (d, cy, u), (_, _, u0) in zip(obs, self.last_obs):
                if abs(cy - self.centers[b]) >= 1.85:
                    continue
                acc = clip((u - u0) * 10, -5.0, 3.0)
                if d < 0 and acc > 1 and -d < 10 + 3.5 * max(0, u - v) + 6 * acc:
                    critical = True
                if 0 < d < 10 + 2 * v and acc < -3:
                    critical = True
            if critical and not cars[a] and left > max(21.0, v * 3.0):
                self.events.append([i, "abort", a, b, 0.0])
                self.target = a
                self.recover = True
                self.stable = self.votes = 0
                self.start = x
                self.length = max(12.0, v * 2.7)
                self.origin = y
                self.slope = clip(tan(yaw), -0.3, 0.3)
        self.last_obs = obs
        if self.lane == b:
            self.state = "cruise"
        elif self.recover:
            self.state = "abort"
            goal = min(4.2, sqrt(3.4 * max(0, left - 6)))
        elif self.target == a:
            wait = max(0, r["start"] - x)
            cap = self.gaps(v, traffic)
            if wait > 0:
                self.state = "approach"
                goal = min(goal, 7.5)
            elif (
                cap is not None
                and left > max(22, v * 3.6) + 5
                and abs(y - self.centers[a]) < 0.35
            ):
                self.votes += 1
                self.state = "ready"
                goal = cap
                if self.votes >= 3:
                    self.start = x
                    self.length = max(21.0, 3.5 * v)
                    self.target = self.other = b
                    self.origin = self.centers[a]
                    self.slope = 0.0
                    self.state = "merge"
                    self.chosen = cap
                    self.events.append([i, "start", a, b, 0.0])
            else:
                self.votes = 0
                self.state = "yield"
                # Make a slot by falling in behind close/approaching traffic.
                crowded = [(d, u) for d, u in traffic if -45 < d < 23]
                if crowded:
                    d, u = min(crowded, key=lambda c: abs(c[0]))
                    # Leave space for tracking and settling even if a fast
                    # vehicle initially several car lengths behind must pass.
                    budget = max(1.0, left - 39.0)
                    aligned = u * budget / (budget + max(0.0, 15.0 - d))
                    goal = min(goal, max(3.1, min(aligned - 1.1, u - 1.8)))
                else:
                    goal = min(goal, 6.0)
            if self.target == a:
                goal = min(goal, sqrt(3.4 * max(0, left - 6)))
                if left < 27:
                    self.state = "stop"
                    goal = 0.0
        if self.target == b and self.lane == a:
            # Re-evaluate longitudinal progress as traffic moves, without
            # changing the committed lane merely because of its speed.
            goal = max(4.2, self.chosen)
        if self.state == "approach":
            ref = self.guide(x, y, yaw, v)
            lanes = [a]
        else:
            lanes, ref = self.track(i, x, y, yaw, v)
        goal, emergency = self.control(goal, v, cars, lanes, set())
        if self.lane == b:
            self.state = "cruise"
        return [self.steer, self.pedal], ref, goal, self.state
