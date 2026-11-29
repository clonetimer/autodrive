import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import sota_final_manual as mod
import sota_final_stage_worker as worker
import sota_final_dispatch as dispatch
import test_sota_final_execution_contract as fixtures
import sota_final_execution_contract as contract


class ManualTests(unittest.TestCase):
    identity = {"run_id": "10", "run_attempt": "1"}

    def plan(self):
        return contract.make_plan(*fixtures.ContractTests().fixtures(), "c"*40)

    def approved(self, plan):
        return mod.approved_record(plan, mod.object_hash(worker.authorization_envelope(plan)), self.identity)

    def test_gate_rejects_absent_or_changed_digest_and_run(self):
        plan = self.plan()
        for bad in (None, "", "a"*64):
            with self.assertRaises(ValueError):
                mod.approved_record(plan, bad, self.identity)
        record = self.approved(plan)
        self.assertEqual(mod.check_approval(plan, record, self.identity), record["authorization_sha256"])
        with self.assertRaises(ValueError):
            mod.check_approval(plan, record, dict(self.identity, run_attempt="2"))
        modified = copy.deepcopy(plan)
        modified["source_tree"] = "d"*40
        with self.assertRaises(ValueError):
            mod.check_approval(modified, record, self.identity)
        record["dispatch_sha256"] = "a"*64
        with self.assertRaises(ValueError):
            mod.check_approval(plan, record, self.identity)

    def test_final_selection_requires_gate_digest(self):
        plan = self.plan()
        arm = plan["arms"][0]
        stage = arm["stages"][0]
        auth = self.approved(plan)
        args = (plan, "final", arm["arm_id"], stage["stage_id"],
                auth["authorization"], auth["authorization_sha256"])
        with patch.object(worker, "git_tree", return_value=plan["source_tree"]):
            with patch.dict(os.environ, {worker.FINAL_APPROVAL_ENV: ""}):
                with self.assertRaisesRegex(ValueError, "disabled"):
                    worker.select_task(*args)
            with patch.dict(os.environ, {worker.FINAL_APPROVAL_ENV: auth["authorization_sha256"]}):
                self.assertEqual(worker.select_task(*args), (arm, stage))

    def test_batch_calls_exact_three_stages_and_cleans_environment(self):
        plan = self.plan()
        approved = self.approved(plan)
        job = dispatch.build_dispatch(plan)["jobs"][0]
        with tempfile.TemporaryDirectory() as tmp, patch.object(mod, "run_identity", return_value=self.identity), patch.object(mod, "run_stage") as stage:
            out = Path(tmp)/"result"
            mod.execute_batch(plan, approved, job["job_id"], out)
            self.assertEqual(stage.call_count, 3)
            self.assertEqual([call.args[4] for call in stage.call_args_list], job["stage_ids"])
            self.assertEqual(mod.read(out/"job.json"), mod.batch_record(plan, job, approved))
            self.assertNotIn(worker.FINAL_APPROVAL_ENV, os.environ)
            with self.assertRaisesRegex(ValueError, "unknown dispatch"):
                mod.execute_batch(plan, approved, "not-a-job", Path(tmp)/"bad")

    def test_full_collection_and_missing_batch_rejection(self):
        plan = self.plan()
        approved = self.approved(plan)
        jobs = dispatch.build_dispatch(plan)["jobs"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"artifacts"
            root.mkdir()
            for job in jobs:
                folder = root/("sota-final-batch-"+job["job_id"])
                for stage in job["stage_ids"]:
                    (folder/"stages"/stage).mkdir(parents=True)
                mod.write(folder/"job.json", mod.batch_record(plan, job, approved))
            norm = Path(tmp)/"normalized"
            extra = root/"unexpected"
            extra.mkdir()
            with self.assertRaisesRegex(ValueError, "batch artifacts"):
                mod.collect_batches(plan, approved, root, norm, self.identity)
            extra.rmdir()
            first = root/("sota-final-batch-"+jobs[0]["job_id"])/"stages"/jobs[0]["stage_ids"][0]
            first.rmdir()
            with self.assertRaisesRegex(ValueError, "batch stages"):
                mod.collect_batches(plan, approved, root, norm, self.identity)
            first.mkdir()
            with patch.object(mod, "collect", return_value={"fixture": True}) as collector:
                self.assertEqual(mod.collect_batches(plan, approved, root, norm, self.identity),
                                 {"fixture": True})
                self.assertEqual(len(list(norm.iterdir())), 75)
                self.assertEqual(sum(len(list(p.iterdir())) for p in norm.iterdir()), 675)
                collector.assert_called_once_with(plan, norm, approved["authorization_sha256"])


if __name__ == "__main__":
    unittest.main()
