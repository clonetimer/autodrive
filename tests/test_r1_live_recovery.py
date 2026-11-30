import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r1_live_recovery_contract import *
import pytest

def frame(k,applied=-.2,authority=.0,base=-.2,post_speed=.6,progress=.08):
    state=np.zeros(62,np.float32);state[0]=.01;state[9]=.5
    return dict(offset=k,state=state.tolist(),frozen_action=[0.,-.2],applied_action=[0.,float(np.float32(applied))],
                base_pedal=base,authority=authority,progress_m=progress,post_speed=post_speed,post_completion=.5,
                collision=False,offroad=False,success=False,terminated=False,truncated=False)

def test_fixed_block_assignments():
    assert all(sorted(assignment(l,s))==[0,0,1,1] for l in LINEAGES for s in SEEDS)
    assert len(SEEDS)*len(LINEAGES)*REPS==84
    assert {s for s in SEEDS if grouping(s)=="internal_check"}==set(CHECK_SEEDS)

def test_guard_never_overrides_negative_gpl_or_active_authority():
    s=frame(0)["state"];a=np.array([.3,-.2],np.float32)
    assert np.array_equal(action_for(s,a,-.19,0.,1,0),a)
    assert np.array_equal(action_for(s,a,-.2,.11,1,0),a)
    assert np.array_equal(action_for(s,a,-.2,0.,1,30),a)
    assert action_for(s,a,-.2,0.,1,0).tolist()==[float(a[0]),.25]

def test_exact_first_trigger_and_ten_second_window():
    seed=SEEDS[0];rep=assignment(101,seed).index(1)
    frames=[frame(k,applied=.25 if 10<=k<40 else -.2) for k in range(110)]
    r=audit_episode(frames,101,seed,rep)
    assert r["trigger"]==10 and r["outcome_steps"]==100 and r["changed_steps"]==30 and r["durable"]
    frames[0]["applied_action"][1]=.25
    with pytest.raises(ValueError):audit_episode(frames,101,seed,rep)

def test_no_historical_fit_or_one_sided_outcome_fit():
    with pytest.raises(ValueError):fit_contrast([])
    assert not support([])["feasibility_gate"]

def test_fit_only_seed_groups_and_fixed_control():
    rows=[]
    fit=[s for s in SEEDS if s not in CHECK_SEEDS]
    for s in SEEDS:
        for arm in (0,1):
            reward=(.4 if arm==1 else 0.) if s in fit[:2] else (0. if arm==1 else .4)
            rows.append(dict(seed=s,split=grouping(s),assigned_arm=arm,complete_outcome=True,
                             reward=reward,positive_changed_steps=int(arm==1),features=[float(arm)]*8))
    assert support(rows)["feasibility_gate"]
    m,check=fit_contrast(rows)
    assert set(m["fit_seed_ids"])==set(fit) and set(check["seed_ids"])==set(CHECK_SEEDS)
    assert m["fit_rows"]==10 and len(m["coefficients"])==9
    assert len(check["policies"])==3
