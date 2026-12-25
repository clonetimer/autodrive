"""Native PGMap corridors with a single station frame shared by ego and traffic.

s is length along the leftmost lane, d is positive to the left. Distances are
metres. Arc radii refer to lane zero (positive left), headings to world +x.
All quantities returned by Road are computed from exported map geometry.
"""

from bisect import bisect_right
from math import atan2, cos, hypot, remainder, sin, tau

WIDTH = 3.5
OFFSET = 65.0
RUNOUT_BLOCKS = 9
HORIZON = 720


def _clamp(x, lo, hi):
    return max(lo, min(x, hi))


def _advance(x, y, h, k, s):
    if not k:
        return (x + s * cos(h), y + s * sin(h), h)
    a = h + s * k
    return x + (sin(a) - sin(h)) / k, y + (cos(h) - cos(a)) / k, a


class Road:
    """Piecewise tangent and circular reference. k is always reference curvature.

    All generated corridors start and end with a tangent, so the two rays
    can be extended for observing traffic ahead and behind the ego vehicle.
    """

    def __init__(self, route):
        self.route = route
        self.geometry = route["geometry"]
        self.starts = []
        self.edges = []
        base = route["origin"]
        for a, b, k in self.geometry:
            if b <= a or (self.edges and a != self.edges[-1]):
                raise ValueError("Noncontiguous reference geometry")
            self.starts.append(base)
            self.edges.append(b)
            base = _advance(*base, k, b - a)
        if not self.starts:
            raise ValueError("Empty route")

    def pose(self, s, d=0.0):
        j = min(len(self.edges) - 1, bisect_right(self.edges, s))
        a, _, k = self.geometry[j]
        x, y, h = _advance(*self.starts[j], k, s - a)
        return x - d * sin(h), y + d * cos(h), h, k

    def locate(self, x, y):
        nearest = float("inf")
        for j, ((a, b, k), (x0, y0, h0)) in enumerate(zip(self.geometry, self.starts)):
            dx, dy = x - x0, y - y0
            ch, sh = cos(h0), sin(h0)
            along = dx * ch + dy * sh
            if k:
                along = atan2(k * along, 1 - k * (-dx * sh + dy * ch)) / k
            if j > 0 or k:
                along = max(0.0, along)
            if j + 1 < len(self.edges) or k:
                along = min(b - a, along)
            rx, ry, h = _advance(x0, y0, h0, k, along)
            sep = (x - rx) ** 2 + (y - ry) ** 2
            if sep <= nearest:
                nearest = sep
                best = a + along, (y - ry) * cos(h) - (x - rx) * sin(h), h, k
        return best

    def avg_curvature(self, s, window, d=0.0):
        """Average lane curvature over a short reference-station window."""
        if window <= 0:
            raise ValueError("A positive preview window is required")
        return (
            sum(
                k / (1 - d * k) * max(0.0, min(b, s + window) - max(a, s))
                for a, b, k in self.geometry
            )
            / window
        )


def _layout(p):
    """Native uses the rightmost circular lane to create each block."""

    def block(name, **params):
        return dict(id=name, pre_block_socket_index=0, **params)

    layout = p["layout"]
    if layout not in ("ramp", "drop", "plain", "connected"):
        raise ValueError(layout)
    ramp = layout in ("ramp", "connected")
    drop = layout in ("drop", "connected")
    n = 3 if drop else 2
    blocks = [{}]
    if ramp:
        blocks.append(block("r", length=p["space"] + 2.0, extension_length=30.0))
    arcs = p["arcs"]
    for i, (r, angle, tangent) in enumerate(arcs):
        if not 0 < angle < 180 or abs(r) <= WIDTH * n:
            raise ValueError("Unsupported circular lane geometry")
        # The signed radius of the rightmost lane increases by its offset.
        rad = abs(r + WIDTH * (n - 1))
        if drop and i == 0:
            tangent = p["space"]
        if i + 1 == len(arcs):
            # Short collinear PG blocks preserve native lane ray localization
            # for fast traffic which continues beyond the measured corridor.
            tangent = 80.0
        blocks.append(
            block(
                "C",
                radius=rad,
                angle=float(angle),
                dir=int(r < 0),
                length=float(tangent),
            )
        )
        if drop and i == 0:
            blocks.append(
                block("y", lane_num=1, length=45.0, bottle_len=20, solid_center_line=0)
            )
            n -= 1
    blocks.extend(block("S", length=80.0) for _ in range(RUNOUT_BLOCKS))
    return blocks


def _read(net, p, names):
    """Read lane zero in order, never taking the disappearing ramp/taper."""
    edges = []
    previous = ">>>"
    ramp = p["layout"] in ("ramp", "connected")
    if not ramp:
        edges.append((">>", ">>>", OFFSET))
    for i, name in enumerate(names, 1):
        for j in range({"C": 2, "r": 3, "y": 2, "S": 1}[name]):
            nxt = f"{i}{name}0_{j}_"
            if name != "r" or j != 0:
                edges.append((previous, nxt, 2.0 if name == "r" and j == 1 else 0.0))
            previous = nxt
    geom = []
    station = 0.0
    zones = []
    finish = None
    end = None
    for j, (a, b, off) in enumerate(edges):
        lane = net.get_lane((a, b, 0))
        length = float(lane.length) - off
        yaw = float(lane.heading_theta_at(off))
        point = list(map(float, lane.position(off, 0)))
        if j == 0:
            origin = point + [yaw]
        elif end is not None:
            if (
                max(
                    hypot(point[0] - end[0], point[1] - end[1]),
                    abs(remainder(yaw - end[2], tau)),
                )
                > 1e-4
            ):
                raise ValueError("Map discontinuity at " + str((a, b)))
        angle = remainder(float(lane.heading_theta_at(lane.length)) - yaw, tau)
        k = angle / length if abs(angle) > 1e-9 else 0.0
        geom.append([station, station + length, k])
        if j == 0 and ramp:
            outer = len(net.graph[a][b]) - 1
            extra = net.get_lane((a, b, outer))
            zones.append(
                dict(
                    source=outer,
                    target=outer - 1,
                    start=0.0,
                    end=float(extra.length) - off,
                    kind="ramp",
                )
            )
        if b.endswith("y0_0_"):
            zones.append(
                dict(source=2, target=1, start=geom[-2][0], end=station, kind="drop")
            )
        station += length
        if k:
            finish = station + 55.0
        end = _advance(*point, yaw, k, length)
    if finish is None:
        finish = float(p.get("finish", 200.0))
    route = dict(
        origin=origin,
        geometry=geom,
        n=len(net.graph[edges[0][0]][edges[0][1]]),
        source=p["lane"],
        zones=zones,
        finish=finish,
    )
    # Validate the reference against every actual mainline lane at mid-section.
    road = Road(route)
    for (a, b, off), (s, t, k) in zip(edges, geom):
        for idx, lane in enumerate(net.graph[a][b]):
            length = (t - s) * (1 + idx * WIDTH * k)
            ds = length / 2
            if off + ds >= lane.length:
                ds = (lane.length - off) / 2
            xy = lane.position(off + ds, 0)
            x, y, _, _ = road.pose(s + ds / (1 + idx * WIDTH * k), -idx * WIDTH)
            if hypot(x - xy[0], y - xy[1]) > 0.002:
                raise ValueError("Lane offset differs from native map")
    # Export one analytic tangent after the last bend instead of ten
    # collinear pieces. Actors spawn in the measured approach and first bend.
    if any(k for _, _, k in geom):
        tail = max(i for i, (_, _, k) in enumerate(geom) if k) + 1
        geom[tail:] = [[geom[tail][0], geom[-1][1], 0.0]]
    return route, edges


def _spawn(road, edges, net, actor):
    s = actor["dx"]
    idx = actor["lane"]
    if (
        s < 0
        and road.route["zones"]
        and road.route["zones"][0]["kind"] == "ramp"
        and s < -2.0
    ):
        a, b = ">>>", "1r0_0_"
        offset = net.get_lane((a, b, idx)).length + 2.0 + s
    else:
        j = min(len(edges) - 1, bisect_right(road.edges, s))
        a, b, d0 = edges[j]
        start, _, k = road.geometry[j]
        offset = d0 + (s - start) * (1 + WIDTH * idx * k)
    lane = net.get_lane((a, b, idx))
    if not 0 <= offset < lane.length:
        raise ValueError("Traffic starts beyond its lane")
    h = float(lane.heading_theta_at(offset))
    return dict(
        spawn_lane_index=(a, b, idx),
        spawn_longitude=float(offset),
        spawn_velocity=[actor["v"] * cos(h), actor["v"] * sin(h)],
        enable_reverse=False,
    )
