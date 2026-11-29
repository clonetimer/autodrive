import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts.sota_final_checkpoint_audit import SOURCE, inspect_archive, validate_sources


class CheckpointAuditTests(unittest.TestCase):
    def test_source_roster(self):
        self.assertEqual(len(validate_sources(json.loads(SOURCE.read_text()))), 75)

    def test_verified_receipt_and_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "arm.zip"
            content = b"checkpoint bytes"
            receipt = dict(schema="sota_r1_arm_v1", method="ppo", seed=101,
                           actual_training_steps=32000, status="development_comparison_complete",
                           final_accessed=False, r1_holdout_accessed=False,
                           suites={"capability": {}}, model_sha256=hashlib.sha256(content).hexdigest())
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("arm/result.json", json.dumps(receipt))
                z.writestr("arm/segment_09/model.zip", content)
            row = dict(method="ppo", budget=32000, lineage=101,
                       archive_sha256=hashlib.sha256(p.read_bytes()).hexdigest())
            result = inspect_archive(p, row)
            self.assertEqual(result["checkpoint_sha256"], {"arm/segment_09/model.zip": receipt["model_sha256"]})
            self.assertFalse(result["episode_executed"])
            with self.assertRaisesRegex(ValueError, "archive SHA"):
                inspect_archive(p, {**row, "archive_sha256": "0" * 64})
            with self.assertRaisesRegex(ValueError, "budget mismatch"):
                inspect_archive(p, {**row, "budget": 200000})
