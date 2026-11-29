import copy
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import sota_final_stage_worker as mod


class WorkerTests(unittest.TestCase):
    def plan(self):
        candidate = dict(method="bc", budget=100000, lineage=202,
                         checkpoint_sha256={"output/student.pt":"a"*64})
        spec = dict(name="curve_tracking", seeds=list(range(65000,65060)))
        arm = dict(arm_id="bc-100000-202", method="bc", budget=100000, lineage=202,
                   candidate=candidate, candidate_sha256=mod.object_hash(candidate),
                   stages=[dict(stage_id="bc-100000-202--curve_tracking", spec=spec,
                                spec_sha256=mod.object_hash(spec))])
        return dict(source_tree="c"*40, runtime={"pip_freeze_sha256":"b"*64},
                    manifest_sha256="d"*64, final_accessed=False,
                    final_authorized=False, arms=[arm])

    def test_authorization_is_independent_and_exact(self):
        plan = self.plan()
        auth = mod.authorization_envelope(plan)
        digest = mod.object_hash(auth)
        mod.verify_authorization(plan, auth, digest)
        for bad_digest in (None, "", "a"*64):
            with self.assertRaisesRegex(ValueError, "authorization"):
                mod.verify_authorization(plan, auth, bad_digest)
        for changed in (dict(auth, planned_rollouts=44999), dict(auth, runtime_assists=True)):
            with self.assertRaisesRegex(ValueError, "binding"):
                mod.verify_authorization(plan, changed, mod.object_hash(changed))
        changed = copy.deepcopy(plan)
        changed["arms"][0]["stages"][0]["spec"]["seeds"][0] += 1
        with self.assertRaisesRegex(ValueError, "binding"):
            mod.verify_authorization(changed, auth, digest)

    def test_final_disabled_even_with_correct_envelope(self):
        plan = self.plan()
        auth = mod.authorization_envelope(plan)
        with patch.object(mod, "git_tree", return_value=plan["source_tree"]):
            with self.assertRaisesRegex(ValueError, "final execution disabled"):
                mod.select_task(plan, "final", "bc-100000-202",
                                "bc-100000-202--curve_tracking", auth, mod.object_hash(auth))

    def test_stage_selection_cannot_escape_development_roster(self):
        plan = self.plan()
        with patch.object(mod, "git_tree", return_value=plan["source_tree"]), patch.object(mod, "smoke_spec") as spec:
            spec.return_value.to_dict.return_value = dict(name="curve_tracking", seeds=[64000,64001,64002])
            arm, stage = mod.select_task(plan, "development", "bc-100000-202")
            self.assertEqual(arm["lineage"], 202)
            self.assertEqual(stage["spec"]["seeds"], [64000,64001,64002])
            with self.assertRaisesRegex(ValueError, "development mode"):
                mod.select_task(plan, "development", arm["arm_id"], arm["stages"][0]["stage_id"])
            spec.return_value.to_dict.return_value = dict(name="curve_tracking", seeds=[65000,65001,65002])
            with self.assertRaisesRegex(ValueError, "development domain"):
                mod.select_task(plan, "development", arm["arm_id"])
            arm["candidate"]["checkpoint_sha256"]["output/student.pt"] = "e"*64
            with self.assertRaisesRegex(ValueError, "candidate binding"):
                mod.select_task(plan, "development", arm["arm_id"])

    def test_weight_bytes_checked(self):
        candidate = self.plan()["arms"][0]["candidate"]
        payload = b"fixture only"
        h = hashlib.sha256(payload).hexdigest()
        candidate["checkpoint_sha256"]["output/student.pt"] = h
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p/"student.pt").write_bytes(payload)
            self.assertEqual(mod.verify_weights(p, candidate), {"student.pt":h})
            (p/"student.pt").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                mod.verify_weights(p, candidate)
            (p/"extra.pt").touch()
            with self.assertRaisesRegex(ValueError, "unexpected"):
                mod.verify_weights(p, candidate)


if __name__ == "__main__":
    unittest.main()
