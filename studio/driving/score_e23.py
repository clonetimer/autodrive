"""Predefined closed-loop task outcomes, independent of controller code."""

from math import sqrt, remainder, tau
from statistics import mean



def comfort(rows):
    da = [abs(a[5] - b[5]) for a, b in zip(rows, rows[1:])]
    lat = [b[1] * remainder(b[4] - a[4], tau) / 0.1 for a, b in zip(rows, rows[1:])]
    return dict(
        steer_mean=mean(da) if da else 0.0,
        peak_lateral=max(map(abs, lat), default=0.0),
        steer_step=max(da, default=0.0),
        lat_jerk_mean=mean(abs(a - b) / 0.1 for a, b in zip(lat, lat[1:]))
        if len(lat) > 1
        else 0.0,
        rms=sqrt(mean((a[3] - a[6]) ** 2 for a in rows)),
    )
