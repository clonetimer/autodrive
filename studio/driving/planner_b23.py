"""Rolling two-lane trajectory selection, SI units. Observations only."""

from planner_a23 import Planner, clip, profile, project, speed_limit, front, safe
from math import atan, tan
from time import perf_counter


class Rolling(Planner):
    def __init__(self, *args):
        super().__init__(*args)
        self.audit = []
        self.obs = []
        self.prev = []
        self.recover = False

    def observe(self, obs):
        self.prev, self.obs = self.obs, obs

    def predict(self, v):
        tracks = []
        for j, (d, y, u) in enumerate(self.obs):
            prior = self.prev[j] if j < len(self.prev) else (d, y, u)
            lat = clip((y - prior[1]) * 10, -2, 2)
            acc = clip((u - prior[2]) * 10, -7, 3)
            tracks.append((d, y, u, lat, acc))
        return tracks

    def rollout(self, v, y, yaw, lane, cap, tracks):
        # 4 s, rear-approach and lateral occupancy evaluated along each trajectory
        Y = self.centers[lane]
        vel = v
        pos = 0.0
        risk = 0.0
        effort = 0.0
        clear = 100.0
        for k in range(1, 17):
            t = k * 0.25
            f = profile(t / 3.6)[0]
            yy = (
                y + (Y - y) * f + tan(yaw) * v * t * (1 - t / 3.6) ** 3
                if t < 3.6
                else Y
            )
            goal = cap
            for d, cy, u, lat, acc in tracks:
                h = min(t, 2.0, -u / acc if acc < 0 else t)
                speed = max(0, u + h * acc)
                ds = d + u * h + 0.5 * acc * h * h + speed * (t - h) - pos
                py = clip(cy + lat * min(t, 1.6), min(self.centers), max(self.centers))
                if abs(yy - py) > 2.3:
                    continue
                gap = abs(ds) - 5
                clear = min(clear, gap)
                closing = (vel - speed) if ds >= 0 else speed - vel
                risk = max(risk, max(0, 3 + 0.9 * max(0, closing) - gap) ** 2)
                if ds >= 0:
                    goal = min(goal, speed_limit(vel, gap, speed))
            acc0 = clip((goal - vel) * 1.35, -4.0, 1.7)
            effort += abs(acc0) * 0.25
            vel = max(0.0, vel + 0.25 * acc0)
            pos += vel * 0.25
        return pos - 0.18 * effort - 5 * risk, clear

    def step(self, i, x, y, yaw, v, cars):
        begin = perf_counter()
        a, b = self.lane, 1 - self.lane
        moving = self.target != a
        tracks = self.predict(v)
        cars = [list(g) for g in cars]
        hazard = False
        rear = False
        block = False
        for d, cy, u, lat, acc in tracks:
            if (
                (cy - self.centers[a]) * lat < 0
                and abs(lat) > 0.09
                and abs(cy - self.centers[a]) < 3.5 + abs(lat)
            ):
                if 0 < d < 45:
                    hazard = True
                    cars[a].append((d, u))
            if abs(cy - self.centers[b]) < 1.85:
                if d < 0 and -d < 8 + 4 * max(0, u - v) + 6 * max(0, acc):
                    rear = True
                if d > 0 and acc < -2.5 and d < 6 + v * 4:
                    block = True
        options = {}
        for l in [a, b]:
            for cap in [self.desired, self.desired * 0.7, max(0.0, v - 2.5)]:
                options[l, cap] = self.rollout(v, y, yaw, l, cap, tracks)

        def best(l):
            return max((q, cap, g) for (k, cap), (q, g) in options.items() if k == l)

        keep, ka, kg = best(a)
        go, kb, bg = best(b)
        # Planning horizon tail, after the short-horizon dynamic forecast.
        self.gain = (
            go
            - keep
            + 0.85
            * (project(v, cars[b], self.desired) - project(v, cars[a], self.desired))
        )
        if moving and not self.recover:
            early = abs(y - self.centers[a]) < 1.9
            if early and kg > 1.5 and (rear or block or bg < 1.5 or go < keep - 6):
                self.events.append([i, "abort", a, b, self.gain])
                self.target = a
                self.recover = True
                self.stable = 0
                self.cool = i + 25
                self.start = x
                self.length = max(10.0, v * 2.6)
                self.origin = y
                self.slope = clip(tan(yaw), -0.3, 0.3)
        if not self.recover and self.target == a and i >= self.cool and not self.locked:
            gap, u = front(0, cars[a])
            available = (gap - 3) / (0.76 * max(0.05, 1 - u / max(v, 0.1)))
            ok = (
                available >= max(13.5, 2.5 * v)
                and self.gain > 6
                and safe(v, cars[b])
                and v > 1.2
                and not (hazard or rear or block)
                and bg > 1
            )
            self.votes = self.votes + 1 if ok else 0
            if self.votes >= 3:
                self.target = b
                self.start = x
                self.length = min(available, max(17, 3.6 * v))
                self.votes = 0
                self.origin = self.centers[a]
                self.slope = 0.0
                self.events.append([i, "start", a, b, self.gain])
        lanes = [a]
        ref = self.centers[a]
        dy = ddy = 0.0
        if self.target != a or self.recover:
            t = clip((x - self.start) / self.length, 0, 1)
            f, p, q = profile(t)
            delta = self.centers[self.target] - self.origin
            # quintic Hermite interpolation, non-zero initial slope on abort
            ref = (
                self.origin
                + f * delta
                + self.length * self.slope * (t - 6 * t**3 + 8 * t**4 - 3 * t**5)
            )
            dy = delta * p / self.length + self.slope * (
                1 - 18 * t * t + 32 * t**3 - 15 * t**4
            )
            ddy = (
                delta * q / self.length**2
                + self.slope * (-36 * t + 96 * t * t - 60 * t**3) / self.length
            )
            if not self.recover:
                lanes = [b] if abs(y - self.centers[a]) > 2.8 else [a, b]
            elif abs(y - self.centers[b]) < 2.45:
                lanes = [a, b]
            self.stable = (
                self.stable + 1
                if abs(y - self.centers[self.target]) < 0.25
                and abs(yaw) < 0.06
                and (t >= 1 or self.recover and t > 0.55)
                else 0
            )
            if self.stable >= 5:
                self.events.append(
                    [
                        i,
                        "recovered" if self.recover else "complete",
                        a,
                        self.target,
                        0.0,
                    ]
                )
                self.lane = self.target
                self.cool = i + 25
                self.stable = 0
                self.recover = False
        steer = (
            atan(2.2 * ddy / (1 + dy * dy) ** 1.5)
            + 1.08 * (atan(dy) - yaw)
            + 0.22 * (ref - y)
        ) / 0.7
        rate = 0.11 if self.recover else 0.045
        self.steer = clip(
            clip(steer, -0.45, 0.45), self.steer - rate, self.steer + rate
        )
        goal = kb if self.target == b else ka
        emergency = False
        for l in lanes:
            g, u = front(0, cars[l])
            goal = min(goal, speed_limit(v, g, u))
            if g < 2 + max(0, v * v - u * u) / 8:
                emergency = True
        acc = clip((goal - v) * 1.35, -4, 1.7)
        pedal = acc / (2.8 if acc >= 0 else 16)
        self.pedal = (
            -0.6 if emergency else clip(pedal, self.pedal - 0.065, self.pedal + 0.065)
        )
        self.audit.append(
            [
                [round(q, 3) for q, g in options.values()],
                self.target,
                round(goal, 3),
                int(hazard) + 2 * int(rear) + 4 * int(block) + 8 * int(emergency),
                round((perf_counter() - begin) * 1000, 4),
            ]
        )
        return [self.steer, self.pedal], ref, goal
