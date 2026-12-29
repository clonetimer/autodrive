"""Rolling planner for parallel straight lanes. Units: metres, seconds, radians.

Only measured state enters step(). Traffic observation order is stable over
one simulation. No trajectory or policy lookup by scene ID.
"""

from math import atan, tan
from time import perf_counter
from planner_a23 import clip, profile, project, speed_limit, front, safe
from planner_b23 import Rolling


class Cruise(Rolling):
    def __init__(self, lane, centers, desired=9.0, locked=False):
        super().__init__(lane, centers, desired, locked)
        assert 2 <= len(centers) <= 4
        self.ballot = None
        self.other = None
        self.preview = 0
        self.preview_rate = 0.045
        self.n = len(centers)

    def assess(self, v, y, yaw, cars, tracks):
        a = self.lane
        rear = set()
        block = set()
        enter = set()
        # Only the onset gap sets the slew. Do not amplify the same
        # transient on each frame as separation falls. A nearly stationary
        # adjacent car still blocks the lane, but cannot trigger pre-braking
        # on its own. Observed lateral entry and emergency checks remain active.
        preview_gap = None
        # Track lateral incursions before the nearest lane index flips.
        for d, cy, u, lat, acc in tracks:
            for k, Y in enumerate(self.centers):
                off = cy - Y
                if off * lat < 0 and abs(lat) > 0.09 and abs(off) < 3.51 and 0 < d < 45:
                    enter.add(k)
                    if (d, u) not in cars[k]:
                        cars[k].append((d, u))
                if abs(off) < 1.85:
                    if d < 0 and -d < 8 + 4 * max(0, u - v) + 6 * max(0, acc):
                        rear.add(k)
                    if 0 < d < 6 + v * 4 and acc < -2.5:
                        block.add(k)
                        if (
                            abs(k - a) == 1
                            and d < 5 + 1.6 * v
                            and 0.35 * v < u < v
                            and self.target == a
                        ):
                            preview_gap = (
                                d if preview_gap is None else min(d, preview_gap)
                            )
        if preview_gap is not None:
            if not self.preview:
                self.preview_rate = clip(
                    0.045 + 0.045 * (1.4 * v + 5 - preview_gap), 0.045, 0.105
                )
            self.preview = 5
        scores = []
        best = []
        value = []
        for l in range(self.n):
            options = []
            for cap in [self.desired, self.desired * 0.7, max(0.0, v - 2.5)]:
                q, g = self.rollout(v, y, yaw, l, cap, tracks)
                scores.append(round(q, 3))
                options.append((q, cap, g))
            best.append(max(options))
            value.append(best[-1][0] + 0.85 * project(v, cars[l], self.desired))
        return best, value, scores, rear, block, enter

    def enough_runout(self, s, v, destination, cars):
        # Per-candidate policy runs only on the discretionary vote.
        return True

    def voluntary_room(self, s, v):
        # Historical policies have no common end-of-route constraint.
        return True

    def decide(self, i, x, y, yaw, v, cars, best, value, rear, block, enter):
        a = self.lane
        moving = self.target != a
        keep, _, kg = best[a]
        if moving:
            b = self.target
            go, _, bg = best[b]
            self.gain = value[b] - value[a]
            # Abort only while physically able to re-enter the original gap.
            early = abs(y - self.centers[a]) < 1.9
            if (
                early
                and kg > 1.5
                and a not in rear
                and (b in rear | block | enter or bg < 1.5 or go < keep - 6)
            ):
                self.events.append([i, "abort", a, b, self.gain])
                self.target = a
                self.recover = True
                self.stable = 0
                self.cool = i + 25
                self.start = x
                self.length = max(11.0, v * 3.15)
                self.origin = y
                self.slope = clip(tan(yaw), -0.3, 0.3)
        if self.recover or self.target != a or i < self.cool or self.locked:
            return
        # Navigation and lane drops have their own entry checks upstream.
        # A change in progress must always retain its abort/return path.
        if not self.voluntary_room(x, v):
            self.votes = 0
            self.ballot = None
            return
        gap, u = front(0, cars[a])
        available = (gap - 3) / (0.76 * max(0.05, 1 - u / max(v, 0.1)))
        choices = []
        for b in (a - 1, a + 1):
            if b < 0 or b >= self.n or b in rear | block | enter:
                continue
            gain = value[b] - value[a]
            # Secondary opportunity only breaks close ties. Never cross two lines at once.
            beyond = 2 * b - a
            if 0 <= beyond < self.n and gain > 0:
                gain += min(4.0, 0.15 * max(0, value[beyond] - value[b]))
            if (
                available >= max(13.5, 2.5 * v)
                and gain > 6
                and safe(v, cars[b])
                and v > 0.7
                and a not in enter
                and best[b][2] > 1
                and self.enough_runout(x, v, b, cars)
            ):
                choices.append((gain, b))
        if not choices:
            self.votes = 0
            self.ballot = None
            return
        self.gain, b = max(choices)
        self.votes = self.votes + 1 if self.ballot == b else 1
        self.ballot = b
        if self.votes >= 3:
            self.target = self.other = b
            self.start = x
            self.length = min(available, max(17, 3.6 * v))
            self.votes = 0
            self.origin = self.centers[a]
            self.slope = 0.0
            self.events.append([i, "start", a, b, self.gain])

    def track(self, i, x, y, yaw, v):
        a = self.lane
        b = self.other
        lanes = [a]
        ref = self.centers[a]
        dy = ddy = 0.0
        taper = 0.0
        if self.target != a or self.recover:
            t = clip((x - self.start) / self.length, 0, 1)
            f, p, q = profile(t)
            if not self.recover:
                taper = clip((t - 0.7) / 0.25, 0, 1)
            delta = self.centers[self.target] - self.origin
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
                self.other = None
        # Low-speed bicycle sideslip correction at the center of mass.
        k = 2.1 - 0.34 * clip((6 - v) / 3, 0, 1)
        # Fade curvature feedforward near the end of a regular change.
        # Steering unwinds sooner while heading/position feedback stays live.
        k *= 1 - 0.50 * taper
        steer = (
            atan(k * ddy / (1 + dy * dy) ** 1.5)
            + 1.08 * (atan(dy) - yaw)
            + 0.21 * (ref - y)
        ) / 0.7
        rate = 0.11 if self.recover else 0.045
        self.steer = clip(
            clip(steer, -0.45, 0.45), self.steer - rate, self.steer + rate
        )
        return lanes, ref

    def acceleration(self, goal, v):
        return clip((goal - v) * 1.35, -4, 1.7)

    def control(self, goal, v, cars, lanes, enter):
        emergency = False
        for l in lanes:
            g, u = front(0, cars[l])
            goal = min(goal, speed_limit(v, g, u))
            # Ease off approaching a slower leader instead of accelerating
            # until the braking envelope becomes active.
            if u < v and goal > v:
                goal = min(goal, max(v, u + 0.32 * (g - 3 - 1.35 * v)))
            if g < 2 + max(0, v * v - u * u) / 8:
                emergency = True
        acc = self.acceleration(goal, v)
        incursion = self.preview > 0 or self.lane in enter
        if self.preview and self.lane not in enter:
            acc = min(acc, -3.6)
        approach = self.preview_rate if self.preview else 0.065
        self.preview = max(0, self.preview - 1)
        pedal = acc / (2.8 if acc >= 0 else (10 if incursion else 16))
        rate = approach if incursion else (0.045 if self.pedal <= 0 else 0.065)
        release = 0.038 if self.pedal < -0.02 else 0.065
        self.pedal = (
            -0.6 if emergency else clip(pedal, self.pedal - rate, self.pedal + release)
        )
        return goal, emergency

    def step(self, i, x, y, yaw, v, cars):
        t = perf_counter()
        a = self.lane
        cars = [list(c) for c in cars]
        best, value, scores, rear, block, enter = self.assess(
            v, y, yaw, cars, self.predict(v)
        )
        self.decide(i, x, y, yaw, v, cars, best, value, rear, block, enter)
        cap = best[self.target][1]
        lanes, ref = self.track(i, x, y, yaw, v)
        goal, emergency = self.control(cap, v, cars, lanes, enter)
        bits = (
            int(a in enter)
            + 2 * int(bool(rear - {a}))
            + 4 * int(bool(block - {a}))
            + 8 * int(emergency)
        )
        self.audit.append(
            [
                scores,
                self.target,
                round(goal, 3),
                bits,
                round((perf_counter() - t) * 1000, 4),
            ]
        )
        return [self.steer, self.pedal], ref, goal
