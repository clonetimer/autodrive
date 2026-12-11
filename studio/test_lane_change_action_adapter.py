import unittest
from test_lane_change_hazard_response import HazardResponseTest
from lane_change_action_adapter import adapt_metadrive_action, LC3PreStepGate

def receipt(state="change_left",steering=.2):
    return {"assist_front_screen":{"clear":True,"closing_current":False},
            "schema":"r1_lane_change_lc3_candidate_v1","state":state,
            "steering_candidate":steering,"actuator_execution":"not_executed"}

class MetaDriveActionAdapterTests(unittest.TestCase):
    def test_disabled_path_preserves_model_action(self):
        action,meta=adapt_metadrive_action([.1,.4],receipt(),enabled=False,steering_sign=1)
        self.assertEqual(action,[.1,.4]);self.assertFalse(meta["applied"])
        self.assertEqual(meta["reason"],"lc3_disabled")
    def test_enabled_path_replaces_steering_only_and_preserves_longitudinal(self):
        action,meta=adapt_metadrive_action([.1,.4],receipt(),enabled=True,steering_sign=-1,steering_blend=1.0)
        self.assertAlmostEqual(action[0],-.2);self.assertEqual(action[1],.4);self.assertTrue(meta["applied"])
        self.assertEqual(meta["longitudinal_source"],"original_model_action")
    def test_default_blend_preserves_part_of_model_steering(self):
        action,meta=adapt_metadrive_action([.1,.4],receipt(),enabled=True,steering_sign=-1)
        self.assertAlmostEqual(action[0],-.095)
        self.assertEqual(action[1],.4)
        self.assertAlmostEqual(meta["steering_blend"],.65)
        self.assertAlmostEqual(meta["signed_candidate_steering"],-.2)

    def test_reduced_blend_limits_candidate_delta_and_preserves_longitudinal(self):
        action,meta=adapt_metadrive_action([0.02,-0.3],receipt("change_right",-.35),
            enabled=True,steering_sign=1,steering_blend=.25)
        self.assertAlmostEqual(action[0],-.0725)
        self.assertEqual(action[1],-.3)
        self.assertAlmostEqual(meta["steering_blend"],.25)

    def test_longitudinal_assist_requires_measured_gap_and_clear_shadow(self):
        r={**receipt("change_right",-.2),"origin_lane_id":"L0","target_lane_id":"R0",
           "current_lane_id":"L0","target_gap_acceptable":True,
           "target_gap_measurements_complete":True,"ego_speed_mps":7.0,
           "target_speed_mps":10.0,"hazard_clear":True}
        action,meta=adapt_metadrive_action([-.1,-.3],r,enabled=True,steering_sign=1,
            steering_blend=.45,longitudinal_assist=True)
        self.assertAlmostEqual(action[1],.08)
        self.assertTrue(meta["longitudinal_assist_applied"])
        for key,value in (("target_gap_acceptable",False),("target_gap_measurements_complete",False),
                          ("hazard_clear",False),("assist_front_screen",None),
                          ("assist_front_screen",{"clear":False})):
            blocked={**r,key:value}
            result,provenance=adapt_metadrive_action([-.1,-.3],blocked,enabled=True,
                steering_sign=1,steering_blend=.45,longitudinal_assist=True)
            self.assertEqual(result[1],-.3)
            self.assertFalse(provenance["longitudinal_assist_applied"])

    def test_longitudinal_assist_never_overrides_when_speed_margin_small(self):
        r={**receipt("return",-.2),"origin_lane_id":"L0","target_lane_id":"L0",
           "current_lane_id":"L1","target_gap_acceptable":True,
           "target_gap_measurements_complete":True,"ego_speed_mps":9.5,
           "target_speed_mps":10.0,"hazard_clear":True}
        action,meta=adapt_metadrive_action([-.1,-.2],r,enabled=True,steering_sign=1,
            steering_blend=.45,longitudinal_assist=True)
        self.assertEqual(action[1],-.2)
        self.assertFalse(meta["longitudinal_assist_applied"])

    def test_invalid_steering_blend_rejected(self):
        for blend in (0,-.1,1.1,float("nan"),True):
            with self.assertRaises(ValueError):
                adapt_metadrive_action([.1,.4],receipt(),enabled=True,steering_sign=1,steering_blend=blend)

    def test_no_sign_calibration_falls_back_to_model(self):
        action,meta=adapt_metadrive_action([.1,.4],receipt(),enabled=True)
        self.assertEqual(action,[.1,.4]);self.assertEqual(meta["reason"],"steering_sign_not_calibrated")
    def test_keep_state_does_not_override_model_steering(self):
        action,meta=adapt_metadrive_action([.1,.4],receipt("keep",0),enabled=True,steering_sign=1)
        self.assertEqual(action,[.1,.4]);self.assertFalse(meta["applied"])
    def test_invalid_candidate_fails_closed(self):
        action,meta=adapt_metadrive_action([.1,.4],receipt("change_left",.9),enabled=True,steering_sign=1)
        self.assertEqual(action,[.1,.4]);self.assertEqual(meta["reason"],"lc3_candidate_invalid")
    def test_receipt_marked_executed_is_not_reapplied(self):
        action,meta=adapt_metadrive_action([.1,.4],{**receipt(),"actuator_execution":"executed"},enabled=True,steering_sign=1)
        self.assertEqual(action,[.1,.4])
        self.assertEqual(meta["reason"],"receipt_is_not_offline_candidate")
    def test_boolean_steering_sign_is_not_a_calibration(self):
        action,meta=adapt_metadrive_action([.1,.4],receipt(),enabled=True,steering_sign=True)
        self.assertEqual(action,[.1,.4])
        self.assertEqual(meta["reason"],"steering_sign_not_calibrated")
    def test_invalid_model_action_rejected(self):
        for action in ([0.1], [float("nan"),.2], [1.1,.2]):
            with self.assertRaises(ValueError):
                adapt_metadrive_action(action,receipt(),enabled=True,steering_sign=1)

class LC3PreStepGateTests(unittest.TestCase):
    def valid_receipt(self, steering=-0.2, state="change_left"):
        return {"assist_front_screen":{"clear":True,"closing_current":False},
            "schema":"r1_lane_change_lc3_candidate_v1","state":state,
                "steering_candidate":steering,"actuator_execution":"not_executed",
                "target_lane_id":["road","section",1],"origin_lane_id":["road","section",0]}

    def test_first_tick_falls_back_then_consumes_previous_observation(self):
        gate=LC3PreStepGate(enabled=True,steering_sign=1)
        first,meta=gate.prepare([0.1,0.3])
        self.assertEqual(first,[0.1,0.3])
        self.assertFalse(meta["applied"])
        gate.observe(self.valid_receipt())
        second,meta=gate.prepare([0.15,0.4])
        self.assertAlmostEqual(second[0],-.0775)
        self.assertEqual(second[1],0.4)
        self.assertAlmostEqual(meta["steering_blend"],.65)
        self.assertTrue(meta["applied"])
        self.assertEqual(meta["receipt_state"],"change_left")
        self.assertEqual(meta["receipt_target_lane_id"],["road","section",1])
        third,meta=gate.prepare([0.05,0.5])
        self.assertEqual(third,[0.05,0.5])
        self.assertFalse(meta["applied"])

    def test_gate_requires_current_hazard_clear_signal_for_longitudinal_assist(self):
        gate=LC3PreStepGate(enabled=True,steering_sign=1,steering_blend=.45,
                            longitudinal_assist=True)
        r={**self.valid_receipt(),"current_lane_id":["road","section",0],
           "target_lane_id":["road","section",1],"target_gap_acceptable":True,
           "target_gap_measurements_complete":True,"ego_speed_mps":7.0,
           "target_speed_mps":10.0}
        gate.observe(r)
        action,meta=gate.prepare([0.0,-.3],hazard_clear=True)
        self.assertAlmostEqual(action[1],.08)
        self.assertTrue(meta["longitudinal_assist_applied"])
        gate.observe(r)
        blocked,meta=gate.prepare([0.0,-.3],hazard_clear=False)
        self.assertEqual(blocked[1],-.3)
        self.assertFalse(meta["longitudinal_assist_applied"])

    def test_disabled_gate_never_applies_candidate(self):
        gate=LC3PreStepGate(enabled=False,steering_sign=1)
        gate.observe(self.valid_receipt())
        action,meta=gate.prepare([0.1,0.2])
        self.assertEqual(action,[0.1,0.2])
        self.assertFalse(meta["applied"])
        self.assertEqual(meta["reason"],"lc3_disabled")

    def test_pending_receipt_cannot_be_overwritten(self):
        gate=LC3PreStepGate(enabled=True,steering_sign=1)
        gate.observe(self.valid_receipt())
        with self.assertRaises(RuntimeError):
            gate.observe(self.valid_receipt())

    def test_reset_discards_previous_episode_receipt(self):
        gate=LC3PreStepGate(enabled=True,steering_sign=1)
        gate.observe(self.valid_receipt())
        gate.reset()
        action,meta=gate.prepare([0.1,0.2])
        self.assertEqual(action,[0.1,0.2])
        self.assertFalse(meta["applied"])


if __name__=="__main__":unittest.main()
