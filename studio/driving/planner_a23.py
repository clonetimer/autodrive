"""Two-lane straight-road baseline. SI units. No learned weights or scene IDs."""

from math import atan, sqrt


def clip(x, a, b):
    return min(b, max(a, x))


def speed_limit(v, g, u):
    # ACC: bumper gap, standstill reserve, time gap and braking envelope
    return max(0, min(u + 0.46 * (g - 3 - 1.35 * v), sqrt(max(0, u * u + 5 * (g - 3)))))


def profile(t):
    t = clip(t, 0, 1)
    return (
        t**3 * (10 - 15 * t + 6 * t * t),
        30 * t * t * (1 - t) ** 2,
        60 * t * (1 - t) * (1 - 2 * t),
    )


def front(x, cars):
    return min(((a - x - 5, b) for a, b in cars if a > x), default=(500, 12))


def project(v, cars, speed):
    g, u = front(0, cars)
    x = 0
    for _ in range(32):
        a = clip((min(speed, speed_limit(v, g - x, u)) - v) * 1.4, -3.5, 1.6)
        v = max(0, v + a * 0.25)
        x += 0.25 * v
        g += 0.25 * u
    return x


def safe(v, cars):
    for d, u in cars:
        if d >= 0 and d < 5 + max(5, 1.25 * v) + max(0, v - u) * 2:
            return False
        if d < 0 and -d < 5 + max(3, u) + max(0, u - v) * 4:
            return False
    return True


class Planner:
    def __init__(self, lane, centers, desired=9.0, locked=False):
        self.lane = self.target = lane
        self.centers = centers
        self.desired = desired
        self.locked = locked
        self.steer = self.pedal = 0.0
        self.cool = 10
        self.votes = 0
        self.stable = 0
        self.events = []
        self.gain = 0.0

    def step(self, i, x, y, yaw, v, cars):
        a, b = self.lane, 1 - self.lane
        if self.target == a and i >= self.cool and not self.locked:
            self.gain = project(v, cars[b], self.desired) - project(
                v, cars[a], self.desired
            )
            gap, u = front(0, cars[a])
            # Reserve 3 m until the body clears the original lane. For a moving
            # lead only the relative closing distance consumes this reserve.
            available = (gap - 3) / (0.76 * max(0.05, 1 - u / max(v, 0.1)))
            self.votes = (
                self.votes + 1
                if available >= max(13.5, 2.5 * v)
                and self.gain > 7
                and safe(v, cars[b])
                and v > 1.2
                else 0
            )
            if self.votes >= 3:
                self.target = b
                self.start = x
                self.length = min(available, max(17, 3.6 * v))
                self.votes = 0
                self.events.append([i, "start", a, b, self.gain])
        lanes = [a]
        dy = ddy = 0.0
        ref = self.centers[a]
        if self.target != a:
            t = (x - self.start) / self.length
            f, p, q = profile(t)
            delta = self.centers[b] - ref
            ref += f * delta
            dy = delta * p / self.length
            ddy = delta * q / self.length**2
            lanes = [b] if abs(y - self.centers[a]) > 2.8 else [a, b]
            self.stable = (
                self.stable + 1
                if t >= 1 and abs(y - self.centers[b]) < 0.25 and abs(yaw) < 0.06
                else 0
            )
            if self.stable >= 5:
                self.events.append([i, "complete", a, b, 0.0])
                self.lane = b
                self.cool = i + 25
                self.stable = 0
        steer = (
            atan(2.2 * ddy / (1 + dy * dy) ** 1.5)
            + 1.08 * (atan(dy) - yaw)
            + 0.22 * (ref - y)
        ) / 0.7
        self.steer = clip(
            clip(steer, -0.45, 0.45), self.steer - 0.045, self.steer + 0.045
        )
        goal = self.desired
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
        return [self.steer, self.pedal], ref, goal
