import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_r1_intersection_reproducibility import compare_raw,raw_tail_hold,PHYSICAL


def episode():
    return dict(seed=66021,agent="agent0",steps=800,success=False,collision=False,
                out_of_road=False,truncated=True,**{k:0.2 for k in PHYSICAL})


def sample(step=1,base=-.2,applied=-.2):
    return dict(step=step,dt=.1,time=step*.1,x=0.,y=0.,speed=.1,lane_offset=0.,
                route_completion=.02,action=[.1,applied],
                learned_adapter_base_longitudinal=base,learned_adapter_applied_longitudinal=applied,
                risk={"front_risk":0.,"rear_risk":0.})


def test_metric_drift_does_not_change_binary_receipt():
    a=episode();b=dict(a,avg_speed_mps=.3)
    r=compare_raw(a,b,{"trace":[sample()]},{"trace":[sample()]})
    assert r["categorical_match"] and not r["episode_metric_match"] and not r["strict_receipt_match"]


def test_tail_action_drift_detected_even_when_summary_equal():
    a=episode()
    r=compare_raw(a,a,{"trace":[sample()]},{"trace":[sample(applied=.1)]})
    assert r["episode_metric_match"] and not r["strict_receipt_match"]
    assert r["failure_tail_differences"]==["tail_action"]


def test_hold_requires_low_speed_and_base_nonpositive_with_small_gpl_correction():
    x=[sample(i) for i in range(1,42)]
    r=raw_tail_hold({"trace":x})
    assert r["samples"]==41 and r["observed_time_span_s"]==pytest.approx(4.) and r["all_tail_samples_hold_proxy"]
    x[-1]["risk"]["front_risk"]=.5
    assert not raw_tail_hold({"trace":x})["all_tail_samples_hold_proxy"]
