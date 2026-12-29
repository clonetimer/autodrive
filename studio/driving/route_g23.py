"""Continuous physics with independent, gap-seeking traffic drivers."""

import logging
from bisect import bisect_right
from math import atan2, ceil, cos, floor, sin

from route_e23 import OFFSET, WIDTH, Road, _advance, _read, _spawn
from route_f23 import blocks_for, command, observe, reference


class CorridorRoad(Road):
    """Index local segments without changing their coordinates or curvature."""

    def __init__(self, route):
        super().__init__(route)
        self.grid = {}
        for j, ((a, b, k), start) in enumerate(zip(self.geometry, self.starts)):
            # Cover every point within 16 m by balls at intervals <= 16 m.
            n = int((b - a) // 16) + 1
            for m in range(n + 1):
                x, y, _ = _advance(*start, k, m * (b - a) / n)
                for u in range(floor((x - 26) / 40), floor((x + 26) / 40) + 1):
                    for v in range(floor((y - 26) / 40), floor((y + 26) / 40) + 1):
                        indexes = self.grid.setdefault((u, v), [])
                        if not indexes or indexes[-1] != j:
                            indexes.append(j)

    def locate(self, x, y):
        nearest = 16.0**2
        best = None
        for j in self.grid.get((floor(x / 40), floor(y / 40)), ()):
            a, b, k = self.geometry[j]
            x0, y0, h0 = self.starts[j]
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
        return best if best is not None else super().locate(x, y)

    def avg_curvature(self, s, window, d=0.0):
        if window <= 0:
            raise ValueError("A positive preview window is required")
        lo = bisect_right(self.edges, s)
        hi = bisect_right(self.edges, s + window) + 1
        return (
            sum(
                k / (1 - d * k) * max(0.0, min(b, s + window) - max(a, s))
                for a, b, k in self.geometry[lo:hi]
            )
            / window
        )


def hint(car, tick):
    d, rate, lat, speed = reference(car.script, tick)
    if tick >= 850:
        p = car.script
        phase = (tick + p["offset"]) % p["period"]
        # A common traffic wave at the head of the group keeps the queue
        # together over kilometres, even after the initial conflict clears.
        speed = p["slow"] if phase < 84 else p["pace"]
        if car.head:
            speed = min(speed, 8.3)
        elif car.trailing:
            speed += 0.4
    return d, rate, lat, speed


def adapt(tm, tick):
    """Only measured traffic and individual driver preferences enter a choice."""
    if tick < 850 or tick % 5:
        return
    reservations = []
    for car in tm._traffic_vehicles:
        s = tm.observed[car][0]
        cars = [st - s for st, *_ in tm.observed.values()]
        car.head = not any(0 < x < 45 for x in cars)
        car.trailing = not any(-40 < x < 0 for x in cars)
        if (
            car.free_after > tick
            and car.script["moves"]
            and car.script["moves"][-1][0] + 49 > tick
        ):
            reservations.append(s)
    for car in tm._traffic_vehicles:
        if car.free_after > tick:
            continue
        s, d, _, v = tm.observed[car]
        lane = round(-d / WIDTH)
        if not 0 <= lane < 3 or abs(d + lane * WIDTH) > 0.3 or v < 6:
            continue
        if any(abs(s - a) < 56 for a in reservations):
            continue
        nearby = [
            (x - s, y, speed)
            for other, (x, y, _, speed) in tm.observed.items()
            if other is not car and abs(x - s) < 75
        ]

        def clear(j, nearby=nearby):
            return [(ds, u) for ds, y, u in nearby if abs(y + j * WIDTH) < 2.4]

        gap, u = min(((dx, w) for dx, w in clear(lane) if dx > 0), default=(100, 12))
        if gap < 28 and car.script["pace"] > u + 0.25:
            car.blocked += 5
        else:
            car.blocked = max(0, car.blocked - 5)
        if car.blocked < car.script["patience"]:
            continue
        options = []
        for b in (lane - 1, lane + 1):
            if not 0 <= b < 3:
                continue
            others = clear(b)
            if any(
                min(abs(dx), abs(dx + (w - v) * 4)) < 14 or dx * (dx + (w - v) * 4) <= 0
                for dx, w in others
            ):
                continue
            head, lead = min(((dx, w) for dx, w in others if dx > 0), default=(80, 12))
            if head > gap + 6 and lead > u - 0.4:
                options.append((head + lead, b))
        if options:
            car.script["moves"].append([tick, max(options)[1], 43])
            car.blocked = 0
            car.free_after = tick + 275
            reservations.append(s)


INITIAL = 50.0


def sections(p):
    """Use short native lane hulls for reliable Bullet ray localization.

    Split long tangents at collinear PG boundaries, without changing the
    centreline or adjusting the engine's off-road/collision decisions.
    """
    first = {"id": "S", "pre_block_socket_index": 0, "length": p["approach"] - INITIAL}
    blocks = [{}, first]
    for block in blocks_for(dict(p, steps=0))[1 : 1 + len(p["arcs"]) + 3]:
        count = ceil(block["length"] / 120)
        block["length"] /= count
        blocks.append(block)
        blocks.extend(dict(first, length=block["length"]) for _ in range(count - 1))
    return blocks


def world(seed, p, dynamics=None):
    from metadrive import MetaDriveEnv
    from metadrive.component.map.pg_map import MapGenerateMethod
    from metadrive.component.vehicle.vehicle_type import TrafficDefaultVehicle
    from metadrive.constants import DEFAULT_AGENT
    from metadrive.manager.traffic_manager import PGTrafficManager
    from metadrive.policy.base_policy import BasePolicy

    update = dynamics.adapt if dynamics else adapt
    target = dynamics.hint if dynamics else hint
    blocks = sections(p)
    names = [b["id"] for b in blocks[1:]]
    cfg = {
        "use_render": False,
        "image_observation": False,
        "start_seed": 0,
        "log_level": logging.ERROR,
        "truncate_as_terminate": False,
        "out_of_road_done": True,
        "vehicle_config": {
            "lidar": {"num_lasers": 0, "distance": 0, "num_others": 0},
        },
    }
    cfg.update(
        map=3,
        num_scenarios=max(seed + 1, 100000),
        horizon=p["steps"] + 5,
        physics_world_step_size=0.05,
        decision_repeat=2,
        map_region_size=2048,
        map_config={
            "type": MapGenerateMethod.PG_MAP_FILE,
            "config": blocks,
            "lane_num": 3,
            "lane_width": WIDTH,
            "start_position": p["start_position"],
            "exit_length": 10.0 + OFFSET + INITIAL,
        },
        traffic_density=0.0,
        random_spawn_lane_index=False,
        agent_configs={
            DEFAULT_AGENT: {
                "spawn_lane_index": (">>", ">>>", p["lane"]),
                "spawn_longitude": OFFSET,
                "spawn_velocity": [p["ego_v"], 0.0],
            }
        },
    )

    class Script(BasePolicy):
        def act(self, *args, **kw):
            car = self.control_object
            tm = car.parent_tm
            tick = self.engine.episode_step - 1
            if tick != tm.cache_tick:
                ego = tm.engine.agent_manager.active_agents[DEFAULT_AGENT]
                tm.observed = {
                    o: observe(tm.road, o) for o in [ego, *tm._traffic_vehicles]
                }
                tm.cache_tick = tick
                update(tm, tick)
            cmd, reaction = command(
                tm.road,
                tm.observed[car],
                target(car, tick),
                tm.observed.values(),
            )
            car.responses += int(reaction)
            return cmd

    original = PGTrafficManager.reset

    def reset(tm):
        original(tm)
        net = tm.engine.current_map.road_network
        route, edges = _read(net, dict(p, layout="plain"), names)
        tm.corridor = route
        tm.road = CorridorRoad(route)
        tm.cache_tick = None
        tm.flow_events = []
        for actor in p["traffic"]:
            cf = dict(tm.engine.global_config["traffic_vehicle_config"])
            cf.update(_spawn(tm.road, edges, net, actor))
            car = tm.spawn_object(TrafficDefaultVehicle, vehicle_config=cf)
            car.script = dict(actor, moves=list(actor["moves"]))
            car.blocked = 0
            car.head = car.trailing = False
            car.offer = None
            car.yield_until = -1
            car.free_after = 1000
            car.parent_tm = tm
            car.responses = 0
            tm.add_policy(car.id, Script, car, tm.generate_seed())
            tm._traffic_vehicles.append(car)

    env = None
    PGTrafficManager.reset = reset
    try:
        env = MetaDriveEnv(cfg)
        env.reset(seed=seed)
        tm = env.engine.traffic_manager
        if len(tm._traffic_vehicles) != len(p["traffic"]):
            raise RuntimeError("Unexpected traffic count")
        for car, spec in zip(
            [env.agent, *tm._traffic_vehicles],
            [{"lane": p["lane"], "dx": 0}, *p["traffic"]],
        ):
            s, d, _, _ = observe(tm.road, car)
            if abs(s - spec["dx"]) > 0.02 or abs(d + WIDTH * spec["lane"]) > 0.02:
                raise ValueError(f"Spawn mismatch {s:.3f}/{d:.3f} vs {spec}")
        return env, tm.corridor
    except BaseException:
        if env is not None:
            env.close()
        raise
    finally:
        PGTrafficManager.reset = original
