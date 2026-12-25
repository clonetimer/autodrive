"""One step extrapolation and bounded noisy traffic observations."""
from math import sin, cos
from random import Random


class Sensing:
    def __init__(self, seed, delayed):
        self.delayed = delayed
        self.rng = Random(seed + 99523)
        self.last = None

    def read(self, now):
        if not self.delayed:
            return now
        # Traffic is received one tick late, with bounded perturbations.
        # Extrapolate to current time. Ego localization is not delayed.
        dt = 0.1 if self.last is not None else 0.0
        result = []
        for x, y, v, h in self.last or now:
            u = max(0.0, v + self.rng.uniform(-0.05, 0.05))
            heading = h + self.rng.uniform(-0.005, 0.005)
            result.append(
                [
                    x + dt * u * cos(heading) + self.rng.uniform(-0.06, 0.06),
                    y + dt * u * sin(heading) + self.rng.uniform(-0.06, 0.06),
                    u,
                    heading,
                ]
            )
        self.last = now
        return result
