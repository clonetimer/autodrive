import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sota_final_input_freeze import freeze_inputs, read_verified_zip
from sota_final_checkpoint_audit import SOURCE, validate_sources


def fixtures():
    source = json.loads(SOURCE.read_text())
    rows = []
    arms = {}
    for row in validate_sources(source):
        method = row["method"]
        hashes = row["expected_weights"] if method == "r1" else {
            "student.pt" if method in ("bc", "dagger") else "model.zip": "a" * 64}
        receipt = dict(row, checkpoint_sha256=hashes, archive_verified=True,
                       model_loaded=False, environment_created=False, episode_executed=False)
        rows.append(receipt)
        if row["lineage"] == 101 and row["budget"] == (None if method == "r1" else 200000):
            arms[method] = dict(method=method, lineage=101, budget=row["budget"], status="complete",
                                new_training_steps=0, runtime_assists=False, final_accessed=False,
                                r1_holdout_accessed=False, source=receipt.copy(),
                                episodes=[{"seed": s} for s in (64000, 64001, 64002)])
    audit = dict(schema="sota_r1_checkpoint_byte_audit_v1", checkpoint_count=75, rows=rows,
                 final_accessed=False, final_authorized=False)
    smoke = dict(schema="sota_r1_final_runner_smoke_matrix_v1", unique_development_cases=3,
                 total_rollouts=27, new_training_steps=0, final_accessed=False,
                 arms=arms, python_version="Python 3.11.18",
                 pip_freeze="stable-baselines3==2.7.1\nnumpy==1.26.4\ngymnasium==1.2.3\ntorch==2.5.1+cpu\n")
    return source, audit, smoke


class InputFreezeTests(unittest.TestCase):
    def test_full_roster_and_no_authorization(self):
        result = freeze_inputs(*fixtures())
        self.assertEqual(result["candidate_count"], 75)
        self.assertEqual(result["planned_rollouts"], 45000)
        self.assertEqual(len(result["proposed_contrasts"]["primary"]), 8)
        self.assertEqual(len(result["proposed_contrasts"]["secondary"]), 16)
        self.assertFalse(result["final_authorized"])
        self.assertFalse(result["final_accessed"])
        self.assertEqual(result["new_rollouts"], 0)

    def test_reject_missing_candidate(self):
        source, audit, smoke = fixtures()
        audit["rows"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete candidate"):
            freeze_inputs(source, audit, smoke)

    def test_reject_smoke_checkpoint_change(self):
        source, audit, smoke = fixtures()
        smoke["arms"]["ppo"]["source"]["checkpoint_sha256"] = {"model.zip": "b" * 64}
        with self.assertRaisesRegex(ValueError, "differs from audit"):
            freeze_inputs(source, audit, smoke)

    def test_reject_holdout_access(self):
        source, audit, smoke = fixtures()
        smoke["final_accessed"] = True
        with self.assertRaisesRegex(ValueError, "invalid smoke envelope"):
            freeze_inputs(source, audit, smoke)

    def test_reject_changed_runtime(self):
        source, audit, smoke = fixtures()
        smoke["pip_freeze"] = smoke["pip_freeze"].replace("numpy==1.26.4", "numpy==2.0.0")
        with self.assertRaisesRegex(ValueError, "runtime pin mismatch"):
            freeze_inputs(source, audit, smoke)

    def test_canonical_distribution_names_preserve_raw_lock(self):
        source, audit, smoke = fixtures()
        smoke["pip_freeze"] = smoke["pip_freeze"].replace("stable-baselines3", "stable_baselines3")
        result = freeze_inputs(source, audit, smoke)
        self.assertEqual(result["runtime"]["pip_freeze"], smoke["pip_freeze"])
        self.assertEqual(result["runtime"]["pip_freeze_sha256"],
                         hashlib.sha256(smoke["pip_freeze"].encode()).hexdigest())

    def test_reject_duplicate_or_wrong_canonical_version(self):
        for suffix in ("stable_baselines3==2.7.1\n", "stable_baselines3==2.8.0\n"):
            source, audit, smoke = fixtures()
            smoke["pip_freeze"] += suffix
            with self.assertRaisesRegex(ValueError, "duplicate runtime pin"):
                freeze_inputs(source, audit, smoke)
        source, audit, smoke = fixtures()
        smoke["pip_freeze"] = smoke["pip_freeze"].replace("stable-baselines3==2.7.1",
                                                           "stable_baselines3==2.8.0")
        with self.assertRaisesRegex(ValueError, "runtime pin mismatch"):
            freeze_inputs(source, audit, smoke)

    def test_archive_digest(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "input.zip"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("receipt.json", "{}")
            pin = {"archive_sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
            self.assertEqual(read_verified_zip(p, pin, "receipt.json"), {})
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                read_verified_zip(p, {"archive_sha256": "0" * 64}, "receipt.json")


if __name__ == "__main__":
    unittest.main()
