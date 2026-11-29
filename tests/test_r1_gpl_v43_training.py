import torch

from scripts.train_r1_gpl_v43 import brake_tail_penalty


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
