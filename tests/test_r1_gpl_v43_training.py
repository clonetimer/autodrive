import torch

from scripts.train_r1_gpl_v43 import brake_tail_penalty, initialize_candidate_from_v42
from src.navigation.gated_longitudinal_adapter import GatedLongitudinalConfig, GatedLongitudinalTemporalAdapter


def test_brake_tail_penalty_only_penalizes_under_delivery():
    teacher = torch.tensor([-0.9, -0.9, -0.2, -0.9])
    predicted = torch.tensor([-0.4, -1.0, -0.1, -0.2])
    intervention = torch.tensor([1, 1, 1, 0], dtype=torch.float32)
    front = torch.tensor([1, 1, 1, 1], dtype=torch.bool)
    loss, count = brake_tail_penalty(predicted, teacher, intervention, front)
    assert count == 2
    assert loss.item() > 0


def test_brake_tail_penalty_is_zero_when_no_strong_front_brake_target():
    teacher = torch.tensor([0.1, -0.2, -0.4])
    predicted = torch.tensor([-0.5, -0.5, -0.5])
    intervention = torch.ones(3)
    front = torch.ones(3, dtype=torch.bool)
    loss, count = brake_tail_penalty(predicted, teacher, intervention, front)
    assert count == 0
    assert loss.item() == 0


def test_candidate_initializer_loads_frozen_v42_weights_for_all_arms():
    config = GatedLongitudinalConfig(state_dim=62, hidden_size=128, history_len=6)
    torch.manual_seed(4321)
    frozen = GatedLongitudinalTemporalAdapter(config)
    state_dict = {key: value.detach().clone() for key, value in frozen.state_dict().items()}
    history = torch.randn(5, 6, 62)
    action = torch.rand(5, 2) * 1.6 - .8
    with torch.no_grad():
        expected = frozen(history, action)
    for variant in ("directional_gate", "brake_tail", "combined", "continuation_control"):
        candidate = initialize_candidate_from_v42(config, state_dict, variant, seed=9876)
        with torch.no_grad():
            actual = candidate(history, action)
        for left, right in zip(expected, actual):
            torch.testing.assert_close(left, right, rtol=0, atol=1e-7)


def test_continuation_control_retains_original_gpl_architecture():
    config = GatedLongitudinalConfig(state_dim=62, hidden_size=128, history_len=6)
    frozen = GatedLongitudinalTemporalAdapter(config)
    control = initialize_candidate_from_v42(config, frozen.state_dict(), "continuation_control", seed=9876)
    assert type(control) is GatedLongitudinalTemporalAdapter
    assert set(control.state_dict()) == set(frozen.state_dict())
    for key, value in frozen.state_dict().items():
        torch.testing.assert_close(control.state_dict()[key], value, rtol=0, atol=0)
