"""Dense urban-speed corridor trials. Randomness enters traffic and map only."""

from math import radians

FAMILIES = ("weave", "contest", "panic", "queue", "navigate", "mixed")


def sample(r, j, long):
    def u(a, b):
        return round(r.uniform(a, b), 4)

    index = j // len(FAMILIES)
    kind = FAMILIES[j % len(FAMILIES)]
    side = 2 * r.randrange(2)
    n = 6 if long else 2
    approach = u(96, 126)
    sign = (-1) ** r.randrange(2)
    arcs = []
    for _ in range(n // 2):
        theta = u(45, 56)
        for direction in (sign, -sign):
            arcs.append(
                [
                    direction * u(82, 108),
                    theta + u(-3, 3),
                    u(114, 139) if long else u(54, 79),
                ]
            )
    length = (
        approach
        + sum(abs(b[0]) * radians(b[1]) for b in arcs)
        + sum(b[2] for b in arcs[:-1])
        + 55
    )
    v = u(7.6, 9.45)
    cruise = u(8.6, 9.5)
    actors = []

    def car(lane, dx, speed, moves=(), speeds=()):
        actors.append(
            dict(
                lane=lane,
                dx=round(dx, 4),
                v=round(speed, 4),
                moves=list(moves),
                speeds=list(speeds),
            )
        )

    go = None
    stops = []
    brake = r.randint(50, 75)
    if kind in ("weave", "contest", "mixed"):
        # Opposite sides enter the same lane. The contest variant has
        # intersecting time windows with much less longitudinal separation.
        t = r.randint(14, 25)
        delay = r.randint(2, 9) if kind == "contest" else r.randint(36, 52)
        inner = u(13, 16) if kind == "contest" else u(17, 21)
        outer = inner + u(19, 23)
        end = t + delay + r.randint(43, 51)
        stops = [[end, end + r.randint(65, 82)]] if kind == "mixed" else []
        car(side, outer, v + u(0.25, 0.85), [[t, 1, r.randint(29, 34)]])
        car(
            2 - side,
            inner,
            v + u(0.05, 0.55),
            [[t + delay, 1, r.randint(27, 34)]],
            [[end, 0], [stops[0][1], cruise]]
            if stops
            else [[end, u(6.4, 7.4)], [end + 46, cruise]],
        )
        if kind == "mixed":
            go = side
        for lane in [0, 2]:
            car(lane, u(61, 67), cruise + u(-0.3, 0.7))
            car(lane, u(86, 93), cruise + u(-0.25, 0.65))
        car(1, u(69, 76), cruise + u(-0.3, 0.3))
        car(1, u(96, 103), cruise + u(-0.3, 0.6))
    elif kind in ("panic", "queue"):
        if kind == "queue":
            v = u(4.8, 6.4)
        count = 3 if kind == "queue" else 1
        for step in range(count):
            off = brake + r.randint(68, 83)
            stops.append([brake, off])
            brake = off + r.randint(90, 115)
        for lane in [1, 0, 2]:
            actions = []
            shift = 0 if lane == 1 else r.randint(-5, 6)
            for k, (a, b) in enumerate(stops):
                actions.extend(
                    [
                        [a + shift, 0],
                        [b + shift, cruise if k == count - 1 else u(4.6, 5.9)],
                    ]
                )
            car(
                lane,
                u(14.5, 18.5) if lane == 1 else u(12, 17),
                v + u(-0.25, 0.3),
                speeds=actions,
            )
            car(lane, u(43, 49), cruise)
            car(lane, u(73, 81), cruise + u(-0.25, 0.7))
    else:
        # Enter the faster adjacent lane when useful. A later route request
        # needs the other side. The destination has traffic front and rear.
        go = 2 - side
        car(1, u(35, 40), u(4.4, 5.1), speeds=[[r.randint(280, 315), cruise]])
        car(1, u(71, 79), cruise)
        car(side, u(56, 61), u(9.7, 10.5))
        car(side, u(83, 89), u(9.7, 10.6))
        car(go, u(15, 20), u(6, 7), speeds=[[205, cruise]])
        car(go, u(39, 46), cruise)
        car(go, u(66, 74), cruise + 0.15)
    # Behind the ego, a queue approaches from each lane. Add a third
    # vehicle ahead of the pack in each lane for the long routes.
    for lane in range(3):
        x = -u(19, 25) if lane == 1 else -u(13.0, 22.0)
        if kind == "navigate" and lane == side:
            x = -u(24, 30)
        speed = v + u(0.3, 1.4)
        if lane == side and kind == "contest":
            speed = u(10.9, 11.9)
        if lane == side and kind == "navigate":
            speed = u(7.6, 8.3)
        car(lane, x, speed)
        car(lane, x - u(21, 27), v + u(0.7, 1.7))
        if long:
            # Propagating slowdowns further along the corridor.
            wave = r.randint(500, 620)
            car(
                lane,
                u(130, 145),
                cruise + u(0, 0.7),
                speeds=[[wave, u(4.0, 6.0)], [wave + r.randint(65, 100), cruise]],
            )
    return dict(
        family=kind,
        layout="plain",
        lane=1,
        approach=approach,
        ego_v=v,
        arcs=arcs,
        steps=2350 if long else 1100,
        goal_lane=go,
        goal_buffer=u(105, 153) if long else u(54, 72),
        stops=stops,
        lagged=bool(index % 2),
        traffic=actors,
        expected_m=length,
    )
