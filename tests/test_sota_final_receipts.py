import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sota_final_receipts as mod
from sota_final_checkpoint_audit import METHODS, BUDGETS, SEEDS
from sota_final_protocol import build_manifest


def episode(seed, success=True):
    return dict(seed=seed, agent="agent0", steps=10, success=success,
                collision=not success, out_of_road=False, truncated=False,
                safety_interventions=0, route_assist_interventions=0,
                route_completion=1.0 if success else .2, avg_speed_mps=5.,
                stall_time_fraction=.1, jerk_rms_mps3=2., inference_p95_ms=.5)


class FinalReceiptTests(unittest.TestCase):
    def test_stage_60_and_75_and_failure_retention(self):
        manifest = build_manifest()
        for suite in ("capability", "interaction"):
            spec = manifest[suite]["stages"][0]
            rows = [episode(s, i != 0) for i, s in enumerate(spec["seeds"])]
            cfg = dict(backend="metadrive", observation="state", num_agents=1,
                       state_schema_version=4, neighbors=6, dt=.1, substeps=5, seed=101,
                       observation_noise=0., dataset=None, safety_supervisor=False,
                       route_assist=False, metadrive_map=spec["metadrive_map"],
                       target_speed=spec["target_speed"], max_steps=spec["max_steps"],
                       metadrive_traffic_density=spec["traffic_density"])
            report = dict(backend="metadrive", observation="state", env_config=cfg,
                          seeds=spec["seeds"], episodes=rows, failure_count=1,
                          world_steps=len(rows)*10)
            complete = dict(status="complete", episodes=len(rows), world_steps=len(rows)*10)
            failures = [dict(seed=rows[0]["seed"], agent="agent0", backend="metadrive",
                             collision=True, out_of_road=False, truncated=False, trace=[{}])]
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                def write(name, data):
                    (root/name).write_text(json.dumps(data), encoding="utf-8")
                write("evaluation.json", report)
                write("evaluation.complete.json", complete)
                write("failure_traces.json", failures)
                receipt = mod.validate_stage(root, spec, 101)
                self.assertEqual(len(receipt["episodes"]), len(rows))
                self.assertTrue(receipt["episodes"][0]["catastrophic"])
                self.assertEqual(len(receipt["sha256"]), 3)
                write("failure_traces.json", [])
                with self.assertRaisesRegex(ValueError, "failure trace roster"):
                    mod.validate_stage(root, spec, 101)
                write("failure_traces.json", failures)
                rows[-1] = rows[0]
                write("evaluation.json", report)
                with self.assertRaisesRegex(ValueError, "episode roster"):
                    mod.validate_stage(root, spec, 101)

    def test_full_synthetic_matrix_and_paired_difference(self):
        manifest = build_manifest()
        specs = [s for u in ("capability", "interaction") for s in manifest[u]["stages"]]
        keys = [(m,b,l) for m in METHODS for b in BUDGETS for l in SEEDS]
        keys += [("r1", None, l) for l in SEEDS]
        arms = []
        for m,b,l in keys:
            stages = []
            for spec in specs:
                rows = [dict(episode(s, m=="r1"), catastrophic=m!="r1") for s in spec["seeds"]]
                stages.append(dict(spec=spec, lineage=l, episodes=rows))
            arms.append(dict(method=m, budget=b, lineage=l, stages=stages))
        with patch.object(mod, "BOOTSTRAP_REPLICATES", 20):
            result = mod.analyze(arms, manifest)
        self.assertEqual(result["rollouts"], 45000)
        self.assertEqual(len(result["comparisons"]), 24)
        self.assertEqual(len(result["arm_summaries"]), 75)
        self.assertEqual(sum(c["family"]=="primary" for c in result["comparisons"]), 8)
        self.assertEqual(result["comparisons"][0]["groups"]["interaction"]["success"],
                         dict(difference=1., ci95=[1.,1.], lineage_differences=[1.,1.,1.]))
        with self.assertRaisesRegex(ValueError, "candidate matrix"):
            mod.analyze(arms[:-1], manifest)
        arms[-1]["stages"][0]["episodes"].pop()
        with self.assertRaisesRegex(ValueError, "episode roster"):
            mod.analyze(arms, manifest)
