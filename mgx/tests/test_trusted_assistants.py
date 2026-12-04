import unittest
from dataclasses import replace
from mgx.trusted_assistants import ASSISTANTS, validate_assistant_registry

class TrustedAssistantRegistryTests(unittest.TestCase):
    def test_sixteen_unique_specialist_blueprints(self):
        self.assertEqual(len(ASSISTANTS),16)
        self.assertEqual(validate_assistant_registry(),())

    def test_no_assistant_can_approve_or_execute(self):
        self.assertTrue(all(not a.can_approve and not a.can_execute for a in ASSISTANTS))

    def test_only_independent_risk_officer_can_veto(self):
        vetoers=[a for a in ASSISTANTS if a.can_veto]
        self.assertEqual([a.assistant_id for a in vetoers],["A12"])
        self.assertEqual(vetoers[0].independence_group,"independent_risk")

    def test_coordinator_cannot_hold_veto(self):
        coordinator=ASSISTANTS[0]
        self.assertFalse(coordinator.can_veto)

    def test_execution_permission_injection_fails_validation(self):
        altered=(replace(ASSISTANTS[0],can_execute=True),)+ASSISTANTS[1:]
        self.assertTrue(any("execution_permission_forbidden" in e for e in validate_assistant_registry(altered)))

    def test_duplicate_identity_fails_validation(self):
        altered=(ASSISTANTS[0],replace(ASSISTANTS[1],assistant_id=ASSISTANTS[0].assistant_id))+ASSISTANTS[2:]
        self.assertIn("duplicate_assistant_id",validate_assistant_registry(altered))

if __name__=="__main__": unittest.main()
