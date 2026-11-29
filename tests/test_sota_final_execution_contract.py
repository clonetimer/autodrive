import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import sota_final_execution_contract as mod
from sota_final_checkpoint_audit import SOURCE, validate_sources


class ContractTests(unittest.TestCase):
    def fixtures(self):
        source = json.loads(SOURCE.read_text())
        rows = [dict(r, archive_verified=True, checkpoint_sha256={"model": "a"*64})
                for r in validate_sources(source)]
        frozen = dict(schema="sota_r1_final_input_pre_freeze_v1", candidate_count=75,
                      planned_rollouts=45000, new_rollouts=0, final_accessed=False,
                      final_authorized=False, candidates=rows,
                      runtime={"pip_freeze_sha256":"b"*64}, proposed_contrasts={})
        provenance = dict(schema="sota_r1_read_only_provenance_v1", freeze=mod.FREEZE,
                          smoke=mod.SMOKE, candidate_count=75, audited_smoke_arms=9,
                          audited_existing_rollouts=27, runtime_sha256="b"*64,
                          new_rollouts=0, new_training_steps=0, final_accessed=False,
                          final_authorized=False)
        return frozen, provenance, source

    def test_fixed_roster_and_hash(self):
        args = self.fixtures()
        plan = mod.make_plan(*args, "c"*40)
        self.assertEqual(len(plan["arms"]), 75)
        self.assertEqual(plan["planned_stage_jobs"], 675)
        self.assertEqual(plan["planned_rollouts"], 45000)
        self.assertFalse(plan["final_authorized"])
        for arm in plan["arms"]:
            self.assertEqual([s for st in arm["stages"] for s in st["spec"]["seeds"]],
                             list(range(65000, 65600)))
        self.assertEqual(mod.object_hash(plan), mod.object_hash(mod.make_plan(*args, "c"*40)))
        changed = copy.deepcopy(plan)
        changed["arms"][0]["stages"][0]["spec"]["seeds"][0] += 1
        self.assertNotEqual(mod.object_hash(plan), mod.object_hash(changed))

    def test_fail_closed(self):
        frozen, provenance, source = self.fixtures()
        bad = dict(provenance, final_authorized=True)
        with self.assertRaisesRegex(ValueError, "provenance"):
            mod.make_plan(frozen, bad, source, "c"*40)
        plan = mod.make_plan(frozen, provenance, source, "c"*40)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "authorization"):
                mod.collect(plan, tmp, "")
            with self.assertRaisesRegex(ValueError, "arm directories"):
                mod.collect(plan, tmp, "d"*64)
            for arm in plan["arms"]:
                (Path(tmp)/arm["arm_id"]).mkdir()
            with self.assertRaisesRegex(ValueError, "stage directories"):
                mod.collect(plan, tmp, "d"*64)
        frozen["candidates"].pop()
        with self.assertRaisesRegex(ValueError, "roster"):
            mod.make_plan(frozen, provenance, source, "c"*40)


if __name__ == "__main__":
    unittest.main()
