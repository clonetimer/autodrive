"""Shared runout for voluntary lane changes, in metres and seconds."""


def runout(speed):
    # Include crossing, settling and room for recovery after an early abort.
    return max(62.0, 8.0 * speed)
