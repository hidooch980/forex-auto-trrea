import unittest

from mgx.financial_market_ecosystem import (
    CONTROL_CAPABILITIES, INSTITUTIONS, MARKET_HALLS, OPERATING_PRINCIPLES,
    InstitutionId, validate_ecosystem,
)
from mgx.market_halls import HALLS


class FinancialMarketEcosystemTests(unittest.TestCase):
    def test_target_ecosystem_registry_is_valid(self):
        self.assertEqual(validate_ecosystem(), ())

    def test_seven_distinct_institutions(self):
        self.assertEqual(len(INSTITUTIONS), 7)
        self.assertEqual({x.institution_id for x in INSTITUTIONS}, set(InstitutionId))

    def test_twelve_market_halls_have_unique_contracts(self):
        self.assertEqual(len(MARKET_HALLS), 12)
        self.assertEqual(len({x.hall_id for x in MARKET_HALLS}), 12)
        self.assertEqual(len(HALLS), 6)  # Existing implemented six-hall router remains a separate current capability.

    def test_cross_cutting_control_domains_are_unique(self):
        self.assertEqual(len(CONTROL_CAPABILITIES), 20)
        self.assertEqual(len({x[0] for x in CONTROL_CAPABILITIES}), 20)

    def test_operating_principles_are_explicit_and_unique(self):
        self.assertIn("research_and_simulation_first", OPERATING_PRINCIPLES)
        self.assertIn("independent_risk_and_audit_veto_is_unoverridable", OPERATING_PRINCIPLES)
        self.assertEqual(len(OPERATING_PRINCIPLES), len(set(OPERATING_PRINCIPLES)))

    def test_every_institution_has_prohibited_actions(self):
        for institution in INSTITUTIONS:
            self.assertTrue(institution.prohibited)
            self.assertTrue(institution.outputs)
            self.assertTrue(institution.mandate)


if __name__ == "__main__":
    unittest.main()
