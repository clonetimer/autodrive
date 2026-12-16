"""Stable MetaDrive lane-index identity regression tests."""
import unittest

from lane_change_diagnostics import diagnose_lane_topology, _lane_local_neighbor_state, diagnose_collision_geometry, DynamicCutInMonitor, build_lane_change_observation_v5


class Lane:
    def __init__(self, index, start=None, end=None):
        self.index = index
        lane_offset=float(index[-1])*4.0
        self.start=start if start is not None else (0.0,lane_offset)
        self.end=end if end is not None else (10.0,lane_offset)

    def local_coordinates(self, position):
        return float(position[0]), float(position[1])

    def heading_theta_at(self, longitudinal):
        return 0.0

    def is_previous_lane_of(self, other):
        return ((self.end[0]-other.start[0])**2+(self.end[1]-other.start[1])**2)**0.5 < 0.1


class Vehicle:
    LENGTH = 4.5

    def __init__(self, lane, x, speed=10.0, vehicle_id="v"):
        self.lane = lane
        self.position = (float(x), 0.0)
        self.speed = float(speed)
        self.heading_theta = 0.0
        self.id = vehicle_id


class Navigation:
    def __init__(self, lanes):
        self.current_ref_lanes = lanes
        self.next_ref_lanes = None
        self.map = None


class LaneIdentityTests(unittest.TestCase):
    def setUp(self):
        self.left = Lane(("road", "section", 0))
        self.current = Lane(("road", "section", 1))
        self.right = Lane(("road", "section", 2))
        self.ego = Vehicle(self.current, 0.0, 12.0, "ego")
        self.ego.navigation = Navigation([self.left, self.current, self.right])

    def test_topology_counts_equivalent_lane_wrappers(self):
        # Traffic vehicles hold distinct Lane wrapper objects with the same
        # stable MetaDrive road-network index as the reference-lane objects.
        front = Vehicle(Lane(("road", "section", 1)), 30.0, 6.0, "front")
        rear = Vehicle(Lane(("road", "section", 1)), -20.0, 14.0, "rear")
        left_actor = Vehicle(Lane(("road", "section", 0)), 10.0, 8.0, "left")
        topology = diagnose_lane_topology(self.ego, [front, rear, left_actor])
        self.assertEqual(topology["status"], "available")
        self.assertEqual(topology["current_lane"]["assigned_vehicle_count"], 2)
        self.assertEqual(topology["current_lane"]["assigned_vehicle_ids"], ["front", "rear"])
        self.assertEqual(topology["left"]["assigned_vehicle_count"], 1)
        self.assertEqual(topology["right"]["assigned_vehicle_count"], 0)

    def test_candidate_kinematics_matches_lane_index_not_object_identity(self):
        front = Vehicle(Lane(("road", "section", 1)), 30.0, 6.0, "front")
        rear = Vehicle(Lane(("road", "section", 1)), -20.0, 14.0, "rear")
        left_actor = Vehicle(Lane(("road", "section", 0)), 10.0, 8.0, "left")
        current = _lane_local_neighbor_state(self.ego, [front, rear, left_actor], self.current)
        left = _lane_local_neighbor_state(self.ego, [front, rear, left_actor], self.left)
        self.assertEqual(current["observed_same_lane_actor_count"], 2)
        self.assertEqual(current["front"]["vehicle_id"], "front")
        self.assertEqual(current["rear"]["vehicle_id"], "rear")
        self.assertEqual(left["observed_same_lane_actor_count"], 1)
        self.assertIsNone(_lane_local_neighbor_state(self.ego, [], self.right)["front"])

    def test_different_lane_index_is_not_counted(self):
        other = Vehicle(Lane(("other", "section", 1)), 5.0, 8.0, "other")
        current = _lane_local_neighbor_state(self.ego, [other], self.current)
        self.assertEqual(current["observed_same_lane_actor_count"], 0)
        topology = diagnose_lane_topology(self.ego, [other])
        self.assertEqual(topology["current_lane"]["assigned_vehicle_count"], 0)

    def test_observation_preserves_explicit_successor_lane_ids(self):
        next_left=Lane(("section","next",0),start=(10.0,0.0),end=(20.0,0.0))
        next_current=Lane(("section","next",1),start=(10.0,4.0),end=(20.0,4.0))
        next_right=Lane(("section","next",2),start=(10.0,8.0),end=(20.0,8.0))
        self.ego.navigation.next_ref_lanes=[next_left,next_current,next_right]
        class RoadNetwork:
            def has_connection(self,left,right):
                # Road-level connectivity deliberately ignores lane index.
                return left[1]==right[0]
        class Map:
            road_network=RoadNetwork()
        self.ego.navigation.map=Map()
        result=build_lane_change_observation_v5(self.ego,[],target_speed_mps=12.0)
        self.assertEqual(result["current_lane"]["lane_id"],["road","section","1"])
        self.assertEqual(result["current_lane"]["connected_next_lane_ids"],[["section","next","1"]])
        self.assertEqual(result["left"]["connected_next_lane_ids"],[["section","next","0"]])
        self.assertEqual(result["right"]["connected_next_lane_ids"],[["section","next","2"]])

    def test_lane_successor_uses_geometric_continuity_not_road_level_connection(self):
        next_merge=Lane(("section","next",0),start=(10.0,4.0),end=(20.0,4.0))
        self.ego.navigation.next_ref_lanes=[next_merge]
        class RoadNetwork:
            def has_connection(self,left,right):
                return left[1]==right[0]
        class Map:
            road_network=RoadNetwork()
        self.ego.navigation.map=Map()
        result=build_lane_change_observation_v5(self.ego,[],target_speed_mps=12.0)
        # Current lane index 1 geometrically continues as next-road lane index 0.
        self.assertEqual(result["current_lane"]["connected_next_lane_ids"],[["section","next","0"]])
        self.assertTrue(result["left"]["route_connectivity_known"])


class CollisionGeometryTests(unittest.TestCase):
    def test_oriented_rectangle_overlap_is_reported_as_candidate(self):
        ego={"x":0.0,"y":0.0,"yaw":0.0,"speed":10.0,"length":4.5,"width":1.8}
        traffic=[{"id":"near","x":0.5,"y":1.0,"yaw":0.0,"speed":8.0,"length":4.6,"width":1.8}]
        result=diagnose_collision_geometry(ego,traffic)
        self.assertEqual(len(result["overlap_candidates"]),1)
        self.assertEqual(result["overlap_candidates"][0]["vehicle_id"],"near")

    def test_separated_vehicle_is_not_overlap_candidate(self):
        ego={"x":0.0,"y":0.0,"yaw":0.0,"speed":10.0,"length":4.5,"width":1.8}
        traffic=[{"id":"far","x":20.0,"y":4.0,"yaw":0.0,"speed":8.0,"length":4.6,"width":1.8}]
        result=diagnose_collision_geometry(ego,traffic)
        self.assertEqual(result["overlap_candidates"],[])
        self.assertEqual(result["nearest_actors"][0]["vehicle_id"],"far")


class DynamicCutInMonitorTests(unittest.TestCase):
    def test_adjacent_actor_closing_laterally_and_longitudinally_is_measured(self):
        monitor=DynamicCutInMonitor()
        ego={"x":0.0,"y":0.0,"yaw":0.0,"speed":10.0,"length":4.5,"width":1.8}
        actor={"id":"cutin","x":10.0,"y":3.5,"yaw":0.0,"speed":8.0,"length":4.6,"width":1.85}
        lane_ids={"cutin":["road","section",0]}
        first=monitor.update(ego,[actor],["road","section",1],lane_ids,1.0)
        self.assertTrue(first["actors"][0]["adjacent_lane_ordinal"])
        actor2={**actor,"x":8.0,"y":2.5}
        second=monitor.update(ego,[actor2],["road","section",1],lane_ids,1.0)
        row=second["actors"][0]
        self.assertGreater(row["lateral_closing_speed_mps"],0)
        self.assertGreater(row["longitudinal_closing_speed_mps"],0)
        self.assertGreater(row["time_to_lateral_overlap_s"],0)
        self.assertGreater(row["time_to_longitudinal_overlap_s"],0)

    def test_reset_clears_previous_actor_trajectory(self):
        monitor=DynamicCutInMonitor()
        ego={"x":0.0,"y":0.0,"yaw":0.0,"speed":10.0,"length":4.5,"width":1.8}
        actor={"id":"cutin","x":10.0,"y":3.5,"yaw":0.0,"speed":8.0,"length":4.6,"width":1.85}
        monitor.update(ego,[actor],["road","section",1],{"cutin":["road","section",0]},0.1)
        monitor.reset()
        result=monitor.update(ego,[actor],["road","section",1],{"cutin":["road","section",0]},0.1)
        self.assertIsNone(result["actors"][0]["lateral_closing_speed_mps"])
        self.assertIsNone(result["actors"][0]["time_to_lateral_overlap_s"])


if __name__ == "__main__":
    unittest.main()
