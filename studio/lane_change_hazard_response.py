"""Experimental pure longitudinal response candidate; no actuator integration."""
from dataclasses import dataclass
import math

@dataclass(frozen=True)
class HazardConfig:
    enabled: bool = False
    pedal_floor: float = -0.25
    pedal_rate_per_s: float = 0.5
    release_s: float = 0.5

class HazardResponse:
    def __init__(self, config=HazardConfig()):
        self.config = config
        if not (-1 <= config.pedal_floor <= 0 and math.isfinite(config.pedal_rate_per_s)
                and config.pedal_rate_per_s > 0 and math.isfinite(config.release_s)
                and config.release_s >= 0):
            raise ValueError("invalid experimental configuration")
        self.clear_s = 0.0
        self.previous = None

    def update(self, pedal, *, conflict, rear_clear, dt):
        """Conflict and rear_clear must be measured booleans from a future adapter.

        Output is a normalized pedal candidate, not calibrated acceleration.
        Missing evidence resets the candidate; original action is unchanged.
        """
        if type(pedal) not in (int, float) or not math.isfinite(pedal) or not -1 <= pedal <= 1:
            raise ValueError("invalid original pedal")
        if type(dt) not in (int, float) or not math.isfinite(dt) or not 0 < dt <= 1:
            raise ValueError("invalid dt")
        if not self.config.enabled or type(conflict) is not bool or rear_clear is not True:
            self.previous = None
            self.clear_s = 0.0
            return pedal, "disabled_or_unavailable"
        self.clear_s = 0.0 if conflict else self.clear_s + dt
        active = conflict or (self.previous is not None and self.clear_s < self.config.release_s)
        if not active and self.previous is None:
            return pedal, "clear"
        target = min(pedal, self.config.pedal_floor) if active else pedal
        previous = pedal if self.previous is None else self.previous
        delta = self.config.pedal_rate_per_s * dt
        candidate = min(pedal, max(previous-delta, min(previous+delta, target)))
        self.previous = candidate if active or candidate < pedal else None
        return candidate, "conflict_response" if active else "release"
