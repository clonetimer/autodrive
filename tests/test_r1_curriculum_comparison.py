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
