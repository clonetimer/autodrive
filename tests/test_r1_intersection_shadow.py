import pytest
from scripts.r1_intersection_shadow_analysis import (
    STAGES, compare_original, longest_run, summarize,
)


def frame(i, *, pedal=-.1, gpl=.01, idm=.5, speed=.1, risk=0., steer=.1):
    action=[steer,pedal+gpl]
    return {"step":i,"dt":.1,"state":[0.]*62,
            "pre":{"speed":speed,"route_completion":.2,"lane_offset":.2,
                   "risk":{"front_risk":risk,"rear_risk":0.}},
            "post":{"time":i*.1,"x":float(i),"y":0.,"speed":speed,"lane_offset":.2,
                    "route_completion":.2},
            "base_action":[0.,pedal],"policy_action":action,"executed_action":action.copy(),
            "gpl_delta":gpl,"route_teacher_target":.2,
            "idm_action":None if idm is None else [.3,idm]}


def test_fixed_development_roster():
    assert set(STAGES["intersection_yield"][1])=={66009,66010,66011}
    assert set(STAGES["intersection_stress"][1])=={66021,66022,66023}
    assert len({s for _,seeds in STAGES.values() for s in seeds})==6


def test_sustained_disagreement_and_risk_boundary():
    frames=[frame(i) for i in range(1,12)]
    s=summarize({"steps":len(frames)},frames)
    assert s["sustained_teacher_progress_disagreement"] is True
    assert s["teacher_progress_disagreement_seconds"]==pytest.approx(1.1)
    frames[5]=frame(6,risk=.5)
    s=summarize({"steps":len(frames)},frames)
    assert not s["sustained_teacher_progress_disagreement"]
    assert s["teacher_progress_disagreement_seconds"]==pytest.approx(1.0)


def test_missing_teacher_is_not_a_disagreement_and_action_leak_fails():
    frames=[frame(1,idm=None)]
    s=summarize({"steps":1},frames)
    assert s["idm_coverage"]==0 and s["teacher_progress_disagreement_seconds"]==0
    frames[0]["executed_action"]=[0.,0.]
    with pytest.raises(ValueError,match="contamination"):
        summarize({"steps":1},frames)


def test_replay_comparison_detects_policy_or_physics_divergence():
    from scripts.r1_intersection_shadow_analysis import CATEGORICAL, PHYSICAL
    e={k:0. for k in PHYSICAL}
    e.update(seed=66021,agent="agent0",steps=1,success=False,collision=False,out_of_road=False,truncated=True)
    f=frame(1)
    ref={"step":1,"action":f["executed_action"].copy(),**f["post"]}
    tail={"trace":[ref]}
    assert compare_original(e,[f],dict(e),tail)["match"]
    ref["action"][1]+=.1
    assert "failure_tail_action" in compare_original(e,[f],dict(e),tail)["differences"]
