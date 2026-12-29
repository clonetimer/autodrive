"""Limit stale virtual following after an observed lateral approach fades (10 Hz)."""

from collections import deque


def easing(history, inward):
    """Require a sustained slowdown in road-relative lateral motion."""
    return (
        len(history) == 6
        and -0.3 < inward < 0.9
        and max(history) >= 1.0
        and history[-3] - inward > 0.22
        and history[-1] > inward - 0.03
    )


class WithdrawalPolicy:
    """Keep the original entry checks. Reassess only speculative longitudinal risk."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._approach = {}
        self._warning_sources = set()
        self._relief = []

    def assess(self, v, y, yaw, cars, tracks):
        result = super().assess(v, y, yaw, cars, tracks)
        self._relief = []
        previous, self._approach = self._approach, {}
        if not self.road or len(tracks) != len(self.intents):
            self._warning_sources.clear()
            return result
        a = self.lane
        c = self.centers[a]
        if not self.preview:
            self._warning_sources.clear()
        for j, ((dx, d, u, _, acc), intent) in enumerate(zip(tracks, self.intents)):
            if not (0 < dx < 30 and abs(intent.lane - a) == 1):
                continue
            # Remember all possible sources of the adjacent brake warning.
            if self.preview == 5 and acc < -2.5 and u < v:
                self._warning_sources.add(j)
            key = (j, a, intent.lane)
            inward = intent.lateral if d < c else -intent.lateral
            s, raw_d, _ = self.previous_offsets[j]
            old = previous.get(key)
            if (
                old
                and abs(s - old[0] - 0.1 * old[2]) < 1.5
                and abs(raw_d - old[1]) < 0.65
                and abs(u - old[2]) < 2
            ):
                history = old[3]
            else:
                history = deque(maxlen=6)
            if (
                self.pedal < -0.04
                and abs(y - c) < 0.2
                and 2.25 < abs(raw_d - y) < 3
                and abs(raw_d - c) > 2.25
                and dx - 5 > max(3 + 1.5 * max(0, v - u), 2 + (v * v - u * u) / 8)
                and u > v - 0.5
                and acc > -1.5
                and easing(history, inward)
            ):
                self._relief.append((j, dx, u))
            history.append(inward)
            self._approach[key] = (s, raw_d, u, history)
        return result

    def _isolated(self, j, x, u, v):
        if self.preview and self._warning_sources != {j}:
            return False
        a = self.lane
        for i, ((dx, d, w, lat, _), intent) in enumerate(
            zip(self.tracks, self.intents)
        ):
            if i == j or not 0 < dx < max(x + 3, 5 + 1.8 * v):
                continue
            # Another leader, swept track or competing entry always has priority.
            if (
                (x, u) == (dx, w)
                or abs(d - self.centers[a]) < 2.2
                or abs(d + lat - self.centers[a]) < 2.2
                or (intent.destination == a and intent.evidence >= 0.2)
            ):
                return False
        return True

    def control(self, goal, v, cars, lanes, enter):
        a = self.lane
        if (
            len(self._relief) == 1
            and self.target == a
            and not self.recover
            and not self.required
            and not self.held
            and not self.prebrake
            and self.neighbour is None
            and self.tick > self.hard_until
        ):
            j, x, u = self._relief[0]
            if (self.preview or (x, u) in cars[a]) and self._isolated(j, x, u, v):
                # Only the extra projected leader is omitted for this command.
                # Retain all raw tracks, switch checks, emergency and slew limits.
                self.preview = 0
                cars = list(cars)
                cars[a] = [r for r in cars[a] if r != (x, u)]
                goal = min(goal, v)
        return super().control(goal, v, cars, lanes, enter)
