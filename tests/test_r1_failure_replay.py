import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location("replay",Path(__file__).resolve().parents[1]/"scripts/run_r1_failure_replay.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_registered_seed_manifest_is_only_consumed_dev_seeds():
    x=m.registered_seed_manifest()
    assert x["scale_dev"]["intersection_stress"]==[57056,57057,57058]
    assert x["sota_dev"]["intersection_stress"]==[64021]
    seeds={s for cohort in x.values() for group in cohort.values() for s in group}
    assert len(seeds)==14 and not seeds.intersection(range(65000,65600))

def test_outcome_and_signed_trace_summary():
    assert m.outcome(dict(success=False,collision=False,out_of_road=True,truncated=False))=="offroad"
    f={"trace":[
      {"time":1.,"navigation_command":"left","lane_offset":.1,"speed":3.,
       "learned_adapter_raw_correction":-.05,"learned_adapter_blend":.5,
       "learned_adapter_base_steering":.1,"learned_adapter_applied_steering":.05,
       "learned_adapter_gate_probability":.01,"learned_adapter_longitudinal_correction":0.,
       "learned_adapter_base_longitudinal":.4,"learned_adapter_applied_longitudinal":.4},
      {"time":1.1,"navigation_command":"left","lane_offset":-.6,"speed":5.,
       "learned_adapter_raw_correction":-.1,"learned_adapter_blend":.8,
       "learned_adapter_base_steering":.2,"learned_adapter_applied_steering":.1,
       "learned_adapter_gate_probability":.02,"learned_adapter_longitudinal_correction":.001,
       "learned_adapter_base_longitudinal":.3,"learned_adapter_applied_longitudinal":.31}]}
    r=m.trace_summary(f)
    assert r["mean_signed_lateral_raw_correction"]==pytest.approx(-.075)
    assert r["mean_signed_longitudinal_applied_minus_base"]==pytest.approx(.005)
    assert r["last_lane_offset"]==pytest.approx(-.6)

def test_trace_rejects_nonmonotone_time():
    with pytest.raises(ValueError,match="nonmonotone"):
        m.trace_summary({"trace":[{"time":2.},{"time":1.}]})

def test_paired_transition():
    a=[dict(success=False,collision=True,out_of_road=False,truncated=False),
       dict(success=True,collision=False,out_of_road=False,truncated=False)]
    b=[dict(success=True,collision=False,out_of_road=False,truncated=False),
       dict(success=False,collision=False,out_of_road=True,truncated=False)]
    assert m.transition(a,b)=={"failure_to_success":1,"success_to_failure":1,"same_outcome":0}
