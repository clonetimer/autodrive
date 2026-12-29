"""One rolling planner. State persists across road geometry and lane transitions."""

from math import atan, tan, sqrt, remainder, tau
from comfort_e23 import Relief
from planner_a23 import clip, front
from merge_d23 import Guidance
from route_e23 import Road


class Unified(Relief):
    def __init__(self, lane, centers, desired=9.0, locked=False, *, road=None):
        super().__init__(lane, centers, desired, locked)
        self.road = road
        self.zones = [] if road is None else road.route["zones"]
        # A lane connector can have its own centreline before joining the
        # shared road. Use that reference until lateral access is open.
        self.route = next((z for z in self.zones if len(z.get("line", [])) > 2), None)
        self.xs = [point[0] for point in self.route["line"]] if self.route else []
        self.ff = 0.0
        self.limit = desired
        self.incentive = None
        self.phase = "cruise"
        self.curvature = 0.0
        self.wait = None
        self.required = False
        self.route_cap = desired

    @classmethod
    def from_map(cls, route, desired=10.0):
        return cls(
            route["source"],
            [-3.5 * j for j in range(route["n"])],
            desired,
            road=Road(route),
        )

    def preview_limit(self, s, d, v):
        # Distance to each upcoming arc minus actuator anticipation. The
        # tightest constraint, not necessarily the first bend, sets the cap.
        cap = self.desired
        if self.road:
            for a, b, k in self.road.geometry:
                if not k or b <= s:
                    continue
                radius = abs(1 / k - d)
                cap = min(cap, sqrt(1.48 * radius + 2.2 * max(0.0, a - s - 1.05 * v)))
        return cap

    def observe_road(self, x, y, yaw, v, actors):
        s, d, h, k = self.road.locate(x, y)
        self.curvature = k
        obs = []
        projected = []
        groups = [[] for c in self.centers]
        for xx, yy, u, hh in actors:
            st, dt, _, _ = self.road.locate(xx, yy)
            j = min(range(len(groups)), key=lambda j: abs(dt - self.centers[j]))
            ds = st - s
            obs.append([ds, dt, u, xx, yy, hh])
            # Convert station separation into travel along the observed
            # lane. Ignore small within-lane wander only in intent detection.
            ang = self.road.pose(st)[2] - h
            gap = ds - dt * ang
            groups[j].append((gap, u))
            projected.append(
                [gap, self.centers[j] if abs(dt - self.centers[j]) < 0.25 else dt, u]
            )
        self.observe(projected)
        return s, d, remainder(yaw - h, tau), obs, groups

    def frame(self, i, x, y, yaw, v, actors):
        s, d, relative, obs, cars = self.observe_road(x, y, yaw, v, actors)
        action, ref, goal = self.step(i, s, d, relative, v, cars)
        return [
            s,
            v,
            action[1],
            d,
            relative,
            action[0],
            ref,
            goal,
            self.target,
            obs,
            x,
            y,
            yaw,
            self.curvature,
            self.phase,
            self.limit,
        ]

    def rollout(self, v, y, yaw, lane, cap, tracks):
        if self.road:
            cap = min(cap, self.preview_limit(self.station, self.centers[lane], v))
        return super().rollout(v, y, yaw, lane, cap, tracks)

    def rear_room(self, s, v, b, cars):
        # The vehicle behind may not yield, even after the lateral move.
        # Forecast relative motion through downstream speed restrictions.
        rear = [(x, w) for x, w in cars[b] if -60 < x < 0]
        if not rear:
            return True
        d = self.centers[b]
        travel = 0.0
        u = v
        st = s
        for j in range(1, 61):
            u = clip(self.preview_limit(st, d, u), u - 1.0, u + 0.65)
            travel += u * 0.5
            st += u * 0.5 / (1 - d * self.road.pose(st)[3])
            if any(
                travel - dx - speed * j * 0.5 < 9 + max(0, speed - u)
                for dx, speed in rear
            ):
                return False
        return True

    def adequate_pace(self, b, v, g, u, gap, w, near):
        return u >= near - 1.5

    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        a = self.lane
        self.wait = None
        self.route_cap = self.desired
        self.required = False
        for z in self.zones:
            src, b = z["source"], z["target"]
            if a != src:
                block.add(src)
                value[src] = -1e3
                continue
            if s < z["start"]:
                self.votes = 0
                return
            self.required = True
            left = z["end"] - s
            if self.recover:
                self.route_cap = min(4.2, sqrt(3.4 * max(0, left - 6)))
                return
            if self.target != a:
                # Recheck conflicts during the reversible part of a merge.
                crisis = any(
                    abs(cy - self.centers[b]) < 1.85
                    and (
                        dx < 0
                        and acc > 1
                        and -dx < 10 + 3.5 * max(0, u - v) + 6 * acc
                        or 0 < dx < 10 + 2 * v
                        and acc < -3
                    )
                    for dx, cy, u, _, acc in self.predict(v)
                )
                if (
                    crisis
                    and abs(d - self.centers[a]) < 1.35
                    and not cars[a]
                    and left > max(21.0, v * 3)
                ):
                    self.events.append([i, "abort", a, b, 0.0])
                    self.target = a
                    self.recover = True
                    self.stable = self.votes = 0
                    self.start = s
                    self.length = max(12.0, v * 2.7)
                    self.origin = d
                    self.slope = clip(tan(yaw), -0.3, 0.3)
                    self.route_cap = 4.2
                else:
                    self.route_cap = max(4.2, self.incentive)
                return
            cap = Guidance.gaps(self, v, cars[b])
            if cap is not None and not self.rear_room(s, v, b, cars):
                cap = None
            if (
                cap is not None
                and left > max(22.0, 3.75 * v) + 6
                and abs(d - self.centers[a]) < 0.35
            ):
                self.votes += 1
                self.route_cap = cap
                if self.votes >= 3:
                    self.start = s
                    self.length = max(21.0, 3.7 * v)
                    self.target = self.other = b
                    self.origin = self.centers[a]
                    self.slope = 0.0
                    self.incentive = cap
                    self.crawl = False
                    self.votes = 0
                    self.events.append([i, "start", a, b, 0.0])
            else:
                self.votes = 0
                self.wait = "yield"
                nearby = [(dx, u) for dx, u in cars[b] if -45 < dx < 23]
                if nearby:
                    dx, u = min(nearby, key=lambda c: abs(c[0]))
                    room = max(1.0, left - 39.0)
                    self.route_cap = max(
                        3.1, min(u * room / (room + max(0.0, 15 - dx)) - 1.1, u - 1.8)
                    )
                else:
                    self.route_cap = 6.0
                self.route_cap = min(self.route_cap, sqrt(3.4 * max(0, left - 6)))
                if left < 28:
                    self.route_cap = 0.0
                    self.wait = "stop"
            return
        if self.road and self.target == a and not self.recover:
            g, u = front(0, cars[a])
            # A route bottleneck ahead caps the achievable cruising gain.
            # Avoid short-lived gaps while parallel queues are restarting.
            near = min(
                [self.desired]
                + [
                    sqrt(1.48 * abs(1 / k - d))
                    for start, end, k in self.road.geometry
                    if k and end > s and start < s + 4 * v
                ]
            )
            for j in (a - 1, a + 1):
                if not 0 <= j < self.n:
                    continue
                gap, w = front(0, cars[j])
                if (
                    self.adequate_pace(j, v, g, u, gap, w, near)
                    or (abs(w - u) < 0.8 and gap < 42)
                    or (gap < g + 14 and gap < 32 and w < self.desired - 1.5)
                ):
                    value[j] = min(value[j], value[a])
        return super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)

    ordinate = Guidance.ordinate

    def track(self, i, s, d, yaw, v):
        if self.route and s < self.route["start"]:
            self.limit = min(self.limit, 7.5)
            return [self.lane], Guidance.guide(self, s, d, yaw, v)
        previous = self.steer
        self.steer -= self.ff
        lanes, ref = super().track(i, s, d, yaw, v)
        if self.road:
            k = self.road.avg_curvature(s - 0.04 * v, max(1.6, 0.36 * v), d)
            self.ff = atan(2.06 * k) / 0.7
            rate = 0.065 if self.recover else 0.045
            self.steer = clip(
                clip(self.steer + self.ff, -0.45, 0.45),
                previous - rate,
                previous + rate,
            )
        return lanes, ref

    def control(self, goal, v, cars, lanes, enter):
        if self.road:
            if self.required:
                goal = self.route_cap
            goal = min(goal, self.limit)
        return super().control(goal, v, cars, lanes, enter)

    def step(self, i, s, d, yaw, v, cars):
        self.station = s
        self.limit = self.preview_limit(s, d, v)
        act, ref, goal = super().step(i, s, d, yaw, v, cars)
        g, u = front(0, cars[self.lane])
        self.phase = (
            "abort"
            if self.recover
            else self.wait or ("merge" if self.required else "change")
            if self.target != self.lane or self.wait
            else "brake"
            if act[1] < -0.045
            else "follow"
            if g < 34 and u < self.desired - 0.25
            else "curve"
            if self.limit < self.desired - 0.05
            else "cruise"
        )
        return act, ref, goal
