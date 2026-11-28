import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_r1_scenarionet as m


def test_fixed_asset_identity_and_horizon():
    assert len(m.SCENARIOS)==3
    assert len({s for s,h in m.SCENARIOS})==3
    assert all(len(h)==64 for s,h in m.SCENARIOS)
    assert m.HORIZON==90
    assert len(m.POLICIES)==3


def test_manifest_rejects_wrong_or_extra_file(tmp_path,monkeypatch):
    expected={"dataset_summary.pkl":m.SUMMARY_SHA,**{m.filename(s):h for s,h in m.SCENARIOS}}
    for k in expected:(tmp_path/k).write_text(k)
    monkeypatch.setattr(m,"sha",lambda p:expected[p.name])
    r=m.manifest(tmp_path)
    assert r["historical_examples"] and not r["independent_final_holdout"] and not r["reactive_traffic"]
    (tmp_path/"extra.pkl").write_text("extra")
    with pytest.raises(ValueError,match="unexpected"):m.manifest(tmp_path)
    (tmp_path/"extra.pkl").unlink()
    monkeypatch.setattr(m,"sha",lambda p:"wrong")
    with pytest.raises(ValueError,match="hash"):m.manifest(tmp_path)


def test_incomplete_matrix_rejected():
    with pytest.raises(ValueError,match="nine"):m.summarize([])
