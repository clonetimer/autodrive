import numpy as np
import torch

from src.navigation.r1_directional_context import (
    directional_context_features_numpy, directional_context_features_torch,
    directional_context_proxy_numpy,
)


def blank_state():
    state = np.zeros((1, 62), dtype=np.float32)
    state[:, 2] = 1.0  # ego yaw aligned with road heading
    return state


def put_neighbor(state, slot, dx, dy, dvx, dvy):
    start = 20 + slot * 7
    state[0, start:start+7] = [dx/60, dy/20, dvx/30, dvy/30, 0, 1, 1]


def test_front_closing_is_not_rear_closing():
    state = blank_state()
    put_neighbor(state, 0, dx=15, dy=0, dvx=-5, dvy=0)
    result = directional_context_proxy_numpy(state)
    assert result["front_closing"].tolist() == [True]
    assert result["rear_closing"].tolist() == [False]
    assert result["features"][0, 0] == 1.0
    assert result["features"][0, 1] == 0.0


def test_rear_closing_is_not_front_closing():
    state = blank_state()
    put_neighbor(state, 0, dx=-15, dy=0, dvx=5, dvy=0)
    result = directional_context_proxy_numpy(state)
    assert result["front_closing"].tolist() == [False]
    assert result["rear_closing"].tolist() == [True]
    assert result["features"][0, 0] == 0.0
    assert result["features"][0, 1] == 1.0


def test_parallel_adjacent_lane_vehicle_is_excluded():
    state = blank_state()
    put_neighbor(state, 0, dx=15, dy=5, dvx=-5, dvy=0)
    result = directional_context_proxy_numpy(state)
    assert not result["front_closing"].any()
    assert not result["rear_closing"].any()


def test_road_frame_rotation_preserves_front_direction():
    state = blank_state()
    angle = np.pi/4
    state[0, 1] = np.sin(angle)
    state[0, 2] = np.cos(angle)
    # Road-forward vector expressed in ego coordinates.
    put_neighbor(state, 0, dx=15*np.cos(angle), dy=-15*np.sin(angle),
                 dvx=-5*np.cos(angle), dvy=5*np.sin(angle))
    result = directional_context_proxy_numpy(state)
    assert result["front_closing"].tolist() == [True]
    assert result["rear_closing"].tolist() == [False]


def test_torch_and_numpy_features_match():
    state = blank_state()
    put_neighbor(state, 0, dx=15, dy=0, dvx=-5, dvy=0)
    put_neighbor(state, 1, dx=-20, dy=0, dvx=3, dvy=0)
    expected = directional_context_features_numpy(state)
    actual = directional_context_features_torch(torch.from_numpy(state)).numpy()
    np.testing.assert_allclose(actual, expected, atol=1e-6, rtol=1e-6)


def test_invalid_state_rejected():
    with np.testing.assert_raises(ValueError):
        directional_context_features_numpy(np.zeros((2, 61), dtype=np.float32))
