"""Restricted 10 Hz brake-release actions for the R simulation study.

The original Q isolated-threat and lateral-easing checks run before a vote.
No access to route identity, future trajectories, or scripts in the policy.
"""

KEEP, NORMAL, EASE = 0, 1, 2


def observation(gap, speed_delta, pedal, step):
    # gap in metres after accounting for one second of closing speed
    return (int(gap >= 6.5), int(speed_delta >= 0.4), int(pedal < -0.32), step)


def release(old, actual, urgent, guarded):
    # Only change the rising slew limit when it is already binding.
    # Leave the current pedal intact if another constraint still asks for braking.
    if urgent or guarded or old >= -0.08 or abs(actual - old - 0.038) > 1e-7:
        return actual
    return min(0.0, old + 0.058)


class Release:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.release_log = []
        self._release_vote = None
        self._release_count = 0
        self._release_last = None

    def choose(self, state):
        return NORMAL

    def _isolated(self, j, x, u, v):
        if not super()._isolated(j, x, u, v):
            return False
        if self.switches or self.standstill or self.tick <= self.launch_until:
            return True
        if (
            not self._release_last
            or self._release_last[0] != j
            or self.tick - self._release_last[1] > 6
        ):
            self._release_count = 0
        self._release_last = j, self.tick
        if self._release_count >= 3:
            return True
        gap = x - 5 - max(0.0, v - u)
        state = observation(gap, u - v, self.pedal, self._release_count)
        action = self.choose(state)
        if action not in (KEEP, NORMAL, EASE):
            raise ValueError("Unknown release action")
        self._release_count += 1
        self._release_vote = (self.tick, state, action, self.pedal)
        return action != KEEP

    def control(self, goal, v, cars, lanes, enter):
        self._release_vote = None
        out = super().control(goal, v, cars, lanes, enter)
        if self._release_vote:
            tick, state, action, old = self._release_vote
            base = self.pedal
            if action == EASE:
                guard = (
                    self.flags in ("brake", "hold", "launch", "cutin", "yield")
                    or self.held
                    or self.standstill
                    or self.tick <= self.hard_until
                    or out[0] < v - 0.01
                    or self.target != self.lane
                    or any(
                        0 < x < 25 and abs(d - self.centers[self.lane]) < 2.2
                        for x, d, *_ in self.tracks
                    )
                )
                self.pedal = release(old, base, out[1], guard)
            self.release_log.append([tick, list(state), action, old, base, self.pedal])
        return out
