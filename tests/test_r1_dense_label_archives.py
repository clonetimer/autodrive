import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from aggregate_r1_progress_conflict_labels import json_receipt

def test_nested_tuple_witness_roundtrip():
    value={"witness_rows":[{"seed":50807,"visible_proxy":[(False,True),(True,False)],
                            "full_proxy":[{"known":False,"flag":False}]}]}
    archived={"witness_rows":[{"seed":50807,"visible_proxy":[[False,True],[True,False]],
                               "full_proxy":[{"known":False,"flag":False}]}]}
    assert value!=archived
    assert json_receipt(value)==archived
    archived["witness_rows"][0]["visible_proxy"][0][1]=False
    assert json_receipt(value)!=archived

def test_no_relaxation_of_counts_or_nonfinite():
    assert json_receipt({"samples":10,"gate":False})!={"samples":9,"gate":False}
    with pytest.raises(ValueError):json_receipt({"metric":float("nan")})
