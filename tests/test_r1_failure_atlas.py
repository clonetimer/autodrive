import importlib.util
import json
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location("atlas", Path(__file__).resolve().parents[1]/"scripts/audit_r1_failure_atlas.py")
atlas = importlib.util.module_from_spec(spec)
spec.loader.exec_module(atlas)

def test_left_censor_and_signed_difference():
    ep = dict(seed=64015, agent="agent0", success=False, collision=True, out_of_road=False, truncated=False)
    f = dict(ep, backend="metadrive", trace=[
        dict(time=1.0, collision=True, learned_adapter_base_longitudinal=.4, learned_adapter_applied_longitudinal=-.2),
        dict(time=1.1, collision=True)])
    result = atlas.window_summary(ep, f, 101, "interaction", "ramp_merge_stress", "abc")
    assert result["collision_onset"]["left_censored"]
    assert result["signed_applied_minus_base"]["mean"] == pytest.approx(-.6)
    assert result["coverage"]["learned_adapter_gate_probability"] == 0
    assert result["teacher_correction"] is None
    assert result["causal_mechanism"] == "unresolved"

def test_observed_onset_and_invalid_time():
    ep = dict(seed=64015, agent="agent0", success=False, collision=False, out_of_road=True, truncated=False)
    f = dict(ep, backend="metadrive", trace=[dict(time=1., out_of_road=False), dict(time=2., out_of_road=True)])
    result = atlas.window_summary(ep, f, 101, "interaction", "ramp_merge_stress", "abc")
    assert result["offroad_onset"] == dict(first_observed_time_s=2., left_censored=False, previous_sample_observed_false=True)
    f["trace"][1]["time"] = 1.
    with pytest.raises(ValueError, match="nonmonotone"):
        atlas.window_summary(ep, f, 101, "interaction", "ramp_merge_stress", "abc")

def test_digest_rejection(tmp_path):
    (tmp_path/"evaluation.json").write_text("{}")
    (tmp_path/"failure_traces.json").write_text("[]")
    with pytest.raises(ValueError, match="digest mismatch"):
        atlas.audit_stage(tmp_path, {"evaluation_sha256":"wrong", "failure_sha256":"wrong"}, [64000,64001,64002], 101, "capability", "curve_tracking")
