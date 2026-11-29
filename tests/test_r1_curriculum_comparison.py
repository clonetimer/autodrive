import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_r1_curriculum_comparison as m

def test_pairs_and_modes_are_fixed():
    assert set(m.PAIRS)=={101,202,303}
    assert len(set(m.PAIRS.values()))==3
    assert m.BUDGET==60
    assert len(set(m.INIT.values()))==3

def test_incomplete_matrix_rejected(tmp_path):
    with pytest.raises(ValueError,match="nine"):
        m.summarize([])

def test_rebuilt_pair_cannot_substitute_wrong_hash(monkeypatch):
    monkeypatch.setattr(m,"audit_run",lambda _:{"seed":101,"mode":"research","hashes":{"base":m.PAIRS[101][0],"lateral":m.PAIRS[101][1]}})
    monkeypatch.setattr(m,"sha",lambda _:"wrong")
    with pytest.raises(ValueError,match="path hash"):
        m.verify_pair("dir","base","lat")


def test_instrumented_rebuild_pair_is_accepted_without_changing_historical_scale_control():
    from scripts.run_r1_curriculum_comparison import PAIRS, REBUILT_PAIRS, approved_rebuilt_pair
    assert approved_rebuilt_pair(101, *REBUILT_PAIRS[101])
    assert approved_rebuilt_pair(202, *REBUILT_PAIRS[202])
    assert approved_rebuilt_pair(303, *REBUILT_PAIRS[303])
    assert not approved_rebuilt_pair(101, "0" * 64, "1" * 64)
    assert PAIRS[101][0] == "850444afba94419a6554ec0a211318f36672f88cc5be5b523c0df8a27666128d"
