import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_r1_frozen_validation as m


def test_freeze_has_three_lineages_and_disjoint_domains():
    p=m.protocol()
    assert len(set(m.FROZEN.values()))==3
    assert p["canonical_lineage"]==101
    assert p["validation_domain"]==[53000,53179]
    assert p["release_reserved"]==[54000,54314] and p["release_unique_scenarios"]>=300
    assert not p["release_auto_execute"] and not p["training_allowed"]


def row(s,stage,success=True,collision=False,offroad=False,route=.99,speed=5.):
    return dict(seed=s,suite_stage=stage,steps=400,success=success,collision=collision,out_of_road=offroad,
        safety_interventions=0,route_assist_interventions=0,route_completion=route,lane_abs_error_m=.1,avg_speed_mps=speed)


def test_gate_never_uses_rounded_rates_or_collision_free_stopping():
    standard=[row(s,"curve_tracking" if s<20 else "ramp_merge") for s in range(100)]
    interaction=[row(100+s,"ramp_merge_stress") for s in range(80)]
    a={"capability":standard,"interaction":interaction}
    assert m.decision(a,a)["passed"]
    b={"capability":standard,"interaction":[row(100+s,"ramp_merge_stress",success=s>=5,collision=s<5) for s in range(80)]}
    assert not m.decision(a,b)["checks"]["interaction_absolute_catastrophic"]
    stopped={"capability":standard,"interaction":[row(100+s,"ramp_merge_stress",speed=.1) for s in range(80)]}
    assert not m.decision(a,stopped)["checks"]["interaction_speed_floor"]


def test_incomplete_validation_matrix_is_not_pass():
    with pytest.raises(ValueError,match="six"):m.summarize([])
