"""Limit only the onset of a speculative adjacent-lane brake request."""


class Precaution:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._last_cues = set()

    def assess(self, v, y, yaw, cars, tracks):
        result = super().assess(v, y, yaw, cars, tracks)
        cues = set()
        certain = False
        for j, (intent, (x, *_)) in enumerate(zip(self.intents, tracks)):
            if not (
                0 < x < 45 and intent.destination == self.lane and intent.evidence >= 0.2
            ):
                continue
            key = (j, intent.lane, intent.destination)
            cues.add(key)
            offset = abs(self.previous_offsets[j][1] - self.centers[intent.lane])
            if (
                key in self._last_cues
                or intent.evidence >= 0.35
                or abs(intent.lateral) >= 0.3
                or offset >= 0.15
                or intent.clearance < 3 + 0.5 * v
            ):
                certain = True
        self._last_cues = cues
        if (
            cues
            and not certain
            and self.prebrake
            and self.target == self.lane
            and not (self.held or self.recover or self.required)
            and not (self.preview or self.switches or result[-1])
            and self.tick > max(self.sweep_until, self.hard_until)
            and self.pedal >= -0.04
        ):
            # Never zero the request. Zero would bypass IntentPlanner.control
            # and could expose positive throttle on the first uncertain tick.
            self.prebrake = min(self.prebrake, max(0.005, 0.04 - self.pedal))
        return result
