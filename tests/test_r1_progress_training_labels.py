import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r1_progress_training_label_contract import STAGES,coverage_gate

def test_fixed_training_only_roster():
    seeds=[s for p in STAGES.values() for s in p["seeds"]]
    assert len(seeds)==len(set(seeds))==10 and all(50000<=s<=52999 for s in seeds)

def test_support_gate_requires_distinct_positive_and_negative_episodes():
    e=dict(steps=100,valid_teacher=100,low_risk_proxy_positive_candidates=100,nonpositive_teacher_candidates=100)
    assert not coverage_gate([e])["exploratory_support_gate_pass"]
    assert coverage_gate([e,e])["exploratory_support_gate_pass"]
    assert not coverage_gate([e,dict(e,valid_teacher=94)])["exploratory_support_gate_pass"]
