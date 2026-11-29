import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import sota_final_dispatch as mod
import sota_final_execution_contract as contract
import test_sota_final_execution_contract as fixtures


class DispatchTests(unittest.TestCase):
    def plan(self):
        return contract.make_plan(*fixtures.ContractTests().fixtures(), "c"*40)

    def test_full_fixed_dispatch(self):
        plan = self.plan()
        dispatch = mod.build_dispatch(plan)
        self.assertEqual(dispatch["planned_jobs"], 225)
        self.assertEqual(dispatch["planned_stage_jobs"], 675)
        self.assertEqual(dispatch["planned_rollouts"], 45000)
        self.assertEqual(len(dispatch["matrix"]["include"]), 225)
        self.assertEqual({j["planned_rollouts"] for j in dispatch["jobs"]}, {180, 195, 225})
        expected = {s["stage_id"] for a in plan["arms"] for s in a["stages"]}
        actual = [s for j in dispatch["jobs"] for s in j["stage_ids"]]
        self.assertEqual(len(actual), 675)
        self.assertEqual(set(actual), expected)
        self.assertEqual(mod.build_dispatch(plan), dispatch)
        self.assertFalse(dispatch["final_authorized"])

    def test_fail_closed_on_changed_roster_or_stage(self):
        plan = self.plan()
        plan["arms"].pop()
        with self.assertRaisesRegex(ValueError, "arm roster"):
            mod.build_dispatch(plan)
        plan = self.plan()
        stage = plan["arms"][0]["stages"][0]
        stage["spec"] = copy.deepcopy(stage["spec"])
        stage["spec"]["seeds"][0] += 1
        stage["spec_sha256"] = mod.object_hash(stage["spec"])
        with self.assertRaisesRegex(ValueError, "stage binding"):
            mod.build_dispatch(plan)
        plan = self.plan()
        plan["final_authorized"] = True
        with self.assertRaisesRegex(ValueError, "sealed"):
            mod.build_dispatch(plan)

    def test_proposal_is_not_authorization(self):
        plan = self.plan()
        dispatch = mod.build_dispatch(plan)
        request = mod.approval_request(plan, dispatch)
        self.assertEqual(request["proposed_envelope_sha256"],
                         mod.object_hash(request["proposed_envelope"]))
        self.assertEqual(request["dispatch_sha256"], mod.object_hash(dispatch))
        self.assertIsNone(request["independent_authorization_sha256"])
        self.assertFalse(request["final_authorized"])
        dispatch["jobs"].pop()
        with self.assertRaisesRegex(ValueError, "dispatch binding"):
            mod.approval_request(plan, dispatch)


if __name__ == "__main__":
    unittest.main()
