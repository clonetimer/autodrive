import hashlib
import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sota_final_runner_smoke import SMOKE_METHODS, SMOKE_SEEDS, source_row, verify_materialized


class FinalRunnerSmokeTests(unittest.TestCase):
    def test_fixed_sources_and_consumed_development_cases(self):
        self.assertEqual(len(SMOKE_METHODS), 9)
        self.assertEqual(SMOKE_SEEDS, (64000, 64001, 64002))
        for method in SMOKE_METHODS:
            row = source_row(method)
            self.assertEqual(row["lineage"], 101)
            self.assertEqual(row["budget"], None if method == "r1" else 200000)
        with self.assertRaisesRegex(ValueError, "unregistered"):
            source_row("new_model")

    def test_worker_rejects_modified_checkpoint_and_wrong_identity(self):
        row = source_row("ppo")
        data = b"synthetic test bytes only"
        h = hashlib.sha256(data).hexdigest()
        receipt = {**row, "archive_verified": True, "checkpoint_sha256": {"a/model.zip": h}}
        with tempfile.TemporaryDirectory() as tmp:
            weights = Path(tmp)
            file = weights / "model.zip"
            file.write_bytes(data)
            self.assertEqual(verify_materialized(weights, receipt), {"model.zip": h})
            with self.assertRaisesRegex(ValueError, "identity"):
                verify_materialized(weights, {**receipt, "lineage": 202})
            file.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                verify_materialized(weights, receipt)
