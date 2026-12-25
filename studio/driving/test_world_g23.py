import unittest
from math import radians
from random import Random

from cases_g23 import sample
from route_e23 import Road
from route_g23 import INITIAL, CorridorRoad, sections


def geometry(p):
    g = [[0.0, INITIAL, 0.0]]
    i = 0
    for block in sections(p)[1:]:
        a = g[-1][1]
        if block["id"] == "C":
            radius, angle, _ = p["arcs"][i]
            b = a + abs(radius) * radians(angle)
            g.append([a, b, 1 / radius])
            a = b
            i += 1
        elif set(block) != {"id", "length", "pre_block_socket_index"}:
            raise ValueError(block)
        assert 0 < block["length"] <= 120
        g.append([a, a + block["length"], 0.0])
    assert i == len(p["arcs"])
    assert abs(b + 55 - p["expected_m"]) < 1e-6
    x, y = p["start_position"]
    return {"geometry": g, "origin": [x + 75, y, 0]}


class WorldTests(unittest.TestCase):
    def test_route_length_and_bounds(self):
        for j in range(15):
            p = sample(Random(j), j, km=5 + j * 5 / 14)
            road = Road(geometry(p))
            for s in range(0, int(p["expected_m"]) + 1, 10):
                x, y, *_ = road.pose(s)
                self.assertLess(max(abs(x), abs(y)), 950)
            for actor in p["traffic"]:
                self.assertGreater(actor["dx"], -65)
                self.assertLess(actor["dx"], p["approach"])

    def test_indexed_projection(self):
        for j in range(3):
            p = sample(Random(j + 260), j)
            road = Road(geometry(p))
            fast = CorridorRoad(geometry(p))
            for s in [-50, *road.edges, *range(0, int(p["expected_m"]), 42)]:
                for d in (-7.3, -1, 1.8):
                    x, y, *_ = road.pose(s, d)
                    self.assertEqual(fast.locate(x, y), road.locate(x, y))
                    self.assertEqual(
                        fast.avg_curvature(s, 10, d), road.avg_curvature(s, 10, d)
                    )
