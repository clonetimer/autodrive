"""Causal, map-relative interaction forecasts on top of F.1.

The track order contract is inherited from Rolling. No map or no heading
observations leaves the original longitudinal and lateral controller intact.
"""

from math import sin, sqrt
from typing import NamedTuple

from planner_a23 import clip
from planner_f231 import QueuePlanner


class Intent(NamedTuple):
    lane: int
    destination: int
    evidence: float
    lateral: float
    closing: float
    clearance: float


class IntentPlanner(QueuePlanner):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.intents = []
        self.previous_offsets = []
        self.prebrake = 0.0

    def preview_limit(self, s, d, v):
        # E.1 bound on a sorted road. Farther arcs can only add distance.
        if self.road is None:
            return self.desired
        cap = self.desired
        for a, b, k in self.road.geometry:
            if not k or b <= s:
                continue
            extra = 2.2 * max(0.0, a - s - 1.05 * (1.5 * v))
            if extra > cap * cap:
                break
            cap = min(cap, sqrt(1.48 * abs(1 / k - d) + extra))
        return cap

    def observe_road(self, x, y, yaw, v, actors):
        result = super().observe_road(x, y, yaw, v, actors)
        s, _, _, raw, _ = result
        forecasts = []
        history = []
        for i, (ds, d, speed, _, _, heading) in enumerate(raw):
            lane = min(range(self.n), key=lambda j: abs(d - self.centers[j]))
            # Use the actor's own road tangent, including when the ego is
            # still on the straight and the actor has entered a curve.
            lateral = speed * sin(heading - self.road.pose(s + ds)[2])
            station = s + ds
            prior = None
            if i < len(self.previous_offsets):
                old_s, old_d, old_v = self.previous_offsets[i]
                if (
                    abs(station - old_s - 0.1 * old_v) < 1.5
                    and abs(d - old_d) < 0.65
                    and abs(speed - old_v) < 2.0
                ):
                    prior = self.intents[i]
            history.append((station, d, speed))
            dest = lane + (1 if lateral < 0 else -1)
            if not 0 <= dest < self.n:
                dest = lane
            # Directional persistence downweights isolated noisy samples.
            # Evidence is a bounded score, not a calibrated probability.
            motion = clip((abs(lateral) - 0.075) / 0.38, 0, 1)
            displacement = (d - self.centers[lane]) * (1 if lateral > 0 else -1)
            motion *= clip(1 + displacement * 3, 0, 1)
            old = (
                prior.evidence
                if prior and prior.lane == lane and prior.destination == dest
                else 0.0
            )
            score = 0.52 * motion + 0.48 * old if lane != dest else 0.0
            closing = (v - speed) if ds >= 0 else (speed - v)
            # Project a short, finite time to potential overlap, using the
            # corrected arc distance already measured by the road adapter.
            dx = self.obs[i][0]
            clearance = abs(dx) - 5 - max(closing, 0) * 1.0
            forecasts.append(Intent(lane, dest, score, lateral, closing, clearance))
        self.intents = forecasts
        self.previous_offsets = history
        return result

    def assess(self, v, y, yaw, cars, tracks):
        result = super().assess(v, y, yaw, cars, tracks)
        self.prebrake = 0.0
        if not self.road or len(tracks) != len(self.intents):
            return result
        _, _, _, rear, block, _ = result
        threat = {}
        for intent, (dx, *_) in zip(self.intents, tracks):
            if intent.evidence < 0.2:
                continue
            dest = intent.destination
            # Reserve the destination of a likely lane changer in
            # addition to its current lane, including from behind.
            # Require stronger evidence for a hard veto than for coasting.
            # Small steering corrections in curves can mimic a first hint.
            if (
                dest != self.lane
                and intent.evidence >= 0.50
                and -38 < dx < 48
                and intent.clearance < 8 + v
            ):
                block.add(dest)
                if dx < 0:
                    rear.add(dest)
            if dest == self.lane and 0 < dx < 45:
                threat[intent.lane] = max(threat.get(intent.lane, 0), intent.evidence)
        # An incursion from one side leaves less room to evade a second.
        # Start shedding closing speed before the nearest-lane index flips.
        for intent, (dx, *_) in zip(self.intents, tracks):
            if (
                abs(intent.lane - self.lane) != 1
                or not 5 < dx < 23
                or intent.closing < 0.35
                or intent.clearance >= 3 + 0.5 * v
            ):
                continue
            own = intent.evidence if intent.destination == self.lane else 0.0
            opposite = max(
                (p for k, p in threat.items() if k != intent.lane), default=0
            )
            if max(own, opposite) < 0.2:
                continue
            need = intent.closing / 1.1 + 0.45 * max(0, 3 + 0.35 * v - intent.clearance)
            confidence = clip(max(own, 0.7 * opposite) * 2.5, 0, 1)
            self.prebrake = max(self.prebrake, min(0.40, need / 6.0) * confidence)
        return result

    def control(self, goal, v, cars, lanes, enter):
        previous = self.pedal
        goal, urgent = super().control(goal, v, cars, lanes, enter)
        if (
            self.prebrake
            and self.road
            and not self.required
            and not self.recover
            and self.target == self.lane
            and not self.held
            and v > 3.5
        ):
            # An added braking request can only tighten the output. Neither
            # the emergency command nor the queue latch is rate-limited.
            requested = max(previous - 0.105, -self.prebrake)
            if requested < self.pedal:
                self.pedal = requested
                self.flags = "yield"
                goal = min(goal, v)
        return goal, urgent
