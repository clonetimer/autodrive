import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location("recurrence",Path(__file__).resolve().parents[1]/"scripts/audit_r1_scale_recurrence.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_outcome_precedence():
    assert m.outcome(dict(success=True,collision=False,out_of_road=False,truncated=False))=="success"
    assert m.outcome(dict(success=False,collision=True,out_of_road=True,truncated=False))=="collision_and_offroad"
    assert m.outcome(dict(success=False,collision=False,out_of_road=False,truncated=True))=="timeout"
    assert m.outcome(dict(success=False,collision=False,out_of_road=False,truncated=False))=="noncatastrophic_failure"

def test_trace_summary_keeps_signed_lateral_and_longitudinal_deltas():
    failure={"trace":[
      {"time":1.0,"navigation_command":"left","lane_offset":0.1,"speed":3.0,
       "learned_adapter_raw_correction":-0.05,"learned_adapter_blend":0.5,
       "learned_adapter_base_steering":0.1,"learned_adapter_applied_steering":0.05,
       "learned_adapter_gate_probability":0.01,"learned_adapter_longitudinal_correction":0.0,
       "learned_adapter_base_longitudinal":0.4,"learned_adapter_applied_longitudinal":0.4},
      {"time":1.1,"navigation_command":"left","lane_offset":-0.6,"speed":5.0,
       "learned_adapter_raw_correction":-0.1,"learned_adapter_blend":0.8,
       "learned_adapter_base_steering":0.2,"learned_adapter_applied_steering":0.1,
       "learned_adapter_gate_probability":0.02,"learned_adapter_longitudinal_correction":0.001,
       "learned_adapter_base_longitudinal":0.3,"learned_adapter_applied_longitudinal":0.31}
    ]}
    r=m.trace_summary(failure)
    assert r["mean_signed_lateral_raw_correction"]==pytest.approx(-0.075)
    assert r["mean_signed_longitudinal_applied_minus_base"]==pytest.approx(0.005)
    assert r["last_lane_offset"]==pytest.approx(-0.6)
    assert r["navigation_commands"]==["left"]

def test_trace_summary_rejects_nonmonotone_time():
    with pytest.raises(ValueError,match="nonmonotone"):
      m.trace_summary({"trace":[{"time":2.0},{"time":1.0}]})

def test_registered_seed_domains_are_disjoint():
    capability=set(range(57000,57015));interaction=set(range(57050,57062))
    assert len(capability)==15 and len(interaction)==12
    assert not capability.intersection(interaction)
    assert not (capability|interaction).intersection(range(65000,65600))
