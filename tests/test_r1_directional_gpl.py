import torch

from src.navigation.gated_longitudinal_adapter import (
    GatedLongitudinalConfig, GatedLongitudinalTemporalAdapter,
)
from src.navigation.r1_directional_gpl import DirectionalGatedLongitudinalTemporalAdapter


def make_models():
    config = GatedLongitudinalConfig(state_dim=62, hidden_size=128, history_len=6)
    torch.manual_seed(1234)
    base = GatedLongitudinalTemporalAdapter(config)
    candidate = DirectionalGatedLongitudinalTemporalAdapter(config)
    candidate.copy_from_v42(base)
    return base, candidate


def test_directional_gate_initialization_is_exact_v42_noop():
    base, candidate = make_models()
    history = torch.randn(8, 6, 62)
    action = torch.rand(8, 2) * 1.6 - .8
    expected = base(history, action)
    actual = candidate(history, action)
    for left, right in zip(expected, actual):
        torch.testing.assert_close(left, right, rtol=0, atol=1e-7)


def test_directional_gate_can_distinguish_front_and_rear_context():
    _, candidate = make_models()
    with torch.no_grad():
        candidate.gate_head.weight.zero_()
        candidate.gate_head.weight[0, -10] = 2.0  # front presence
        candidate.gate_head.weight[0, -9] = -2.0  # rear presence
        candidate.gate_head.bias.zero_()
    front = torch.zeros(1, 6, 62)
    rear = torch.zeros(1, 6, 62)
    front[:, :, 2] = 1.0
    rear[:, :, 2] = 1.0
    front[:, -1, 20:27] = torch.tensor([.25, 0., -.1, 0., 0., 1., 1.])
    rear[:, -1, 20:27] = torch.tensor([-.25, 0., .1, 0., 0., 1., 1.])
    action = torch.zeros(1, 2)
    front_gate = candidate(front, action)[4]
    rear_gate = candidate(rear, action)[4]
    assert front_gate.item() > rear_gate.item()


def test_steering_is_structurally_unchanged():
    _, candidate = make_models()
    history = torch.randn(4, 6, 62)
    action = torch.tensor([[.1, .2], [-.4, .3], [.7, -.2], [0., 0.]])
    output = candidate(history, action)[0]
    torch.testing.assert_close(output[:, 0], action[:, 0], rtol=0, atol=0)
