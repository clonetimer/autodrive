"""Protect cross-side prebraking when longitudinal overlap is predicted."""

from collections import deque
from precaution_q23 import Precaution as OnsetPolicy


def signals(lane, intents, tracks):
    return {
        (j, intent.lane, lane)
        for j, (intent, (x, *_)) in enumerate(zip(intents, tracks))
        if 0 < x < 45 and intent.destination == lane and intent.evidence >= 0.2
    }


def opposed_cues(lane, intents, tracks):
    """Return cue keys whose opposite adjacent lane has a front conflict.

    Intent.clearance is the projected one-second bumper gap, not a lateral
    collision prediction. Rear vehicles must not trigger stronger braking.
    """
    sides = {
        intent.lane - lane
        for intent, (x, *_) in zip(intents, tracks)
        if x > 0 and abs(intent.lane - lane) == 1 and intent.clearance < 0
    }
    if not sides:
        return set()
    return {key for key in signals(lane, intents, tracks) if lane - key[1] in sides}


class Precaution(OnsetPolicy):
    """Only repeated cues from a single actor can qualify for Q's relief."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._recent_sources = deque(maxlen=30)

    def assess(self, v, y, yaw, cars, tracks):
        seen = signals(self.lane, self.intents, tracks)
        # Keep Q's veto for sustained signals. A cue may be transient noise
        # only when the same actor is the sole source over the past 3 s.
        if seen:
            repeated = len(seen) == 1 and set().union(*self._recent_sources) == seen
            if not repeated or opposed_cues(self.lane, self.intents, tracks):
                self._last_cues.update(seen)
        self._recent_sources.append(seen)
        return super().assess(v, y, yaw, cars, tracks)
