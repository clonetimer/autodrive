"""Stop-retention revision. The original F evidence and scoring stay intact."""

from planner_a23 import clip, front
from planner_f23 import TrafficPlanner


class QueuePlanner(TrafficPlanner):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.standstill = False
        self.motion_ticks = 0
        self.hard_until = -1

    def queue_brake_step(self, previous, v, gap, u, enter):
        return 0.115

    def control(self, goal, v, cars, lanes, enter):
        previous = self.pedal
        goal, urgent = super().control(goal, v, cars, lanes, enter)
        if not self.road or self.required:
            return goal, urgent
        gap, u = min((front(0, cars[k]) for k in lanes), default=(500, 12))
        if any(
            0 < x < 24
            and abs(y - self.centers[self.lane]) < 1.8
            and a < -3.8
            and speed < v - 0.65
            and v > 5
            for x, y, speed, _, a in self.tracks
        ):
            self.hard_until = self.tick + 10
        if self.tick <= self.hard_until and v > 3 and u < v:
            # Account for the transient before the brake command builds.
            space = max(0.5, gap - 4 + u * u / 13 - 0.4 * v)
            need = v * v / (2 * space)
            if need > 2.6:
                step = self.queue_brake_step(previous, v, gap, u, enter)
                self.pedal = min(
                    self.pedal, max(previous - step, -clip(need / 8, 0, 0.56))
                )
                self.flags = "brake"
        # The ordinary gap controller may ask to advance a few metres
        # immediately after braking to zero. Once halted, tolerate a larger
        # residual gap. Release only after two observations of actual motion
        # or a clear path, independently of the simulated release schedule.
        if (
            v < 0.20
            and u < 0.32
            and gap < 12
            and self.target == self.lane
            and not self.recover
        ):
            self.standstill = True
        if self.standstill:
            self.motion_ticks = self.motion_ticks + 1 if u > 0.38 or gap > 14 else 0
            if self.motion_ticks >= 2:
                self.standstill = self.held = False
                self.motion_ticks = 0
                self.launch_until = self.tick + 32
                self.flags = "launch"
            else:
                self.held = True
                self.flags = "hold"
                self.pedal = min(self.pedal, -0.06)
                goal = 0.0
        return goal, urgent
