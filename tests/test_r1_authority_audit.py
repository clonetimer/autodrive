"""Synthetic arrays test the audit only; no driving performance is inferred."""
import sys
from pathlib import Path
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import r1_authority_audit as r1


def example():
    state = np.zeros((4, 27))
    state[2:, 26] = 1
    return dict(state=state, seed=np.array([47000]*4), step=np.arange(4),
                lateral_action=np.zeros((4, 2)),
                learner_action=np.array([[0, 0], [0, 0], [0, -.2], [0, 0]]),
                teacher_longitudinal=np.array([-.4, 0, -.5, 0]),
                counterfactual_safety_intervention=np.array([1, 0, 1, 0]),
                collision=np.array([0, 0, 0, 1]), out_of_road=np.zeros(4),
                success=np.zeros(4), environment_safety_intervention=np.zeros(4))


def test_missing_or_wrong_weight_never_passes(tmp_path):
    wrong = tmp_path / "wrong.pt"
    wrong.write_bytes(b"not a model")
    r = r1.preflight(wrong, tmp_path / "missing.pt")
    assert r["status"] == "blocked"
    assert not r["checks"]["base"]["ok"]
    assert r["checks"]["lateral"]["actual_sha256"] is None


def test_presence_bound_and_under_braking():
    r = r1.diagnose(example())
    assert r["hard_gate_unrepresentable_steps"] == 1
    assert r["hard_gate_mse_lower_bound_all_steps"] == pytest.approx(.04)
    assert r["no_visible_neighbor"]["under_braking_steps"] == 1
    assert r["visible_neighbor"]["under_braking_steps"] == 1
    assert r["episodes"][0]["first_failure_step"] == 3


def test_empty_groups_are_null():
    a = example()
    a["state"][:, 26] = 0
    r = r1.diagnose(a)
    assert r["visible_neighbor"]["steps"] == 0
    assert r["visible_neighbor"]["learner_teacher_mae"] is None


@pytest.mark.parametrize("field,value", [
    ("seed", np.array([48000]*4)), ("seed", np.array([49000]*4)),
    ("step", np.array([0, 1, 1, 3])),
    ("teacher_longitudinal", np.array([0, 0, 0, np.nan])),
    ("learner_action", np.ones((4, 2)))])
def test_invalid_data_rejected(field, value):
    a = example()
    a[field] = value
    with pytest.raises(ValueError):
        r1.diagnose(a)


def test_run_audit_partial_and_wrong_stage_seed(tmp_path):
    import json
    (tmp_path / "run_config.json").write_text(json.dumps({
        "split": "authority_train", "base_model_sha256": r1.BASE,
        "lateral_adapter_sha256": r1.LATERAL, "stages": list(r1.STAGES),
        "seeds_per_stage": 1, "iterations": 1}))
    d = tmp_path / "iteration_0"
    d.mkdir()
    p = d / "curve_tracking.npz"
    np.savez(p, **example())
    p.with_suffix(".json").write_text(json.dumps({"status": "complete",
        "stage": "curve_tracking", "mix_beta": 1.0, "environment_safety": True}))
    r = r1.audit_run(tmp_path)
    assert r["status"] == "partial"
    assert len(r["stages"]) == 1 and len(r["missing"]) == 4
    a = example()
    a["seed"][:] = 47001
    np.savez(p, **a)
    with pytest.raises(ValueError, match="stage seed mismatch"):
        r1.audit_run(tmp_path)
