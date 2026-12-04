import unittest

from mgx.departments import DEPARTMENTS
from mgx.financial_advisory import ADVISERS
from mgx.market_halls import HALLS
from mgx.think_tank import THOUGHT_ROLES
from mgx.trusted_assistants import ASSISTANTS
from mgx.organization import (
    ASSET_COUNCIL_SEATS, DEBATE_SEATS, DIVISIONS, FINANCIAL_ADVISER_ROLE_COUNT,
    INDEPENDENT_OVERSIGHT, MARKET_HALL_IDS, SHARED_SERVICES,
    THOUGHT_ROLE_COUNT, TRUSTED_ASSISTANT_BLUEPRINT_COUNT,
    DivisionId, validate_organization,
)


class OrganizationArchitectureTests(unittest.TestCase):
    def test_canonical_organization_is_valid(self):
        self.assertEqual(validate_organization(
            department_ids=(d.department_id for d in DEPARTMENTS),
            hall_ids=(h.hall_id for h in HALLS),
        ), ())

    def test_exactly_four_core_divisions(self):
        self.assertEqual({d.division_id for d in DIVISIONS}, set(DivisionId))
        self.assertEqual(len(DIVISIONS), 4)

    def test_all_twelve_departments_have_one_primary_owner_or_independent_oversight(self):
        assigned = [item for division in DIVISIONS for item in division.department_ids]
        assigned += list(INDEPENDENT_OVERSIGHT["department_ids"])
        expected = {d.department_id for d in DEPARTMENTS}
        self.assertEqual(set(assigned), expected)
        self.assertEqual(len(assigned), len(set(assigned)))

    def test_independent_audit_is_direct_to_owner_and_unoverridable(self):
        self.assertEqual(INDEPENDENT_OVERSIGHT["reports_to"], "OWNER_DIRECT")
        self.assertEqual(INDEPENDENT_OVERSIGHT["may_be_overridden_by"], ())
        self.assertEqual(INDEPENDENT_OVERSIGHT["department_ids"], ("D12",))

    def test_six_market_halls_match_implemented_registry(self):
        self.assertEqual(set(MARKET_HALL_IDS), {h.hall_id for h in HALLS})
        self.assertEqual(len(HALLS), 6)

    def test_seven_asset_council_functions_are_distinct(self):
        self.assertEqual(len(ASSET_COUNCIL_SEATS), 7)
        self.assertEqual(len(set(ASSET_COUNCIL_SEATS)), 7)

    def test_four_sided_debate_is_distinct(self):
        self.assertEqual(set(DEBATE_SEATS),
                         {"bull", "bear", "adversarial_critic", "independent_judge"})

    def test_shared_service_registry_is_complete(self):
        self.assertEqual(len(SHARED_SERVICES), 10)
        self.assertEqual(len({s[0] for s in SHARED_SERVICES}), 10)

    def test_existing_thought_roles_and_assistant_blueprints_match_architecture(self):
        self.assertEqual(len(THOUGHT_ROLES), THOUGHT_ROLE_COUNT)
        self.assertEqual(len(ASSISTANTS), TRUSTED_ASSISTANT_BLUEPRINT_COUNT)
        self.assertEqual(FINANCIAL_ADVISER_ROLE_COUNT, 16)
        self.assertEqual(len(ADVISERS), FINANCIAL_ADVISER_ROLE_COUNT)

    def test_invalid_duplicate_department_ownership_fails(self):
        divisions = list(DIVISIONS)
        first = divisions[0]
        second = divisions[1]
        from dataclasses import replace
        divisions[1] = replace(second, department_ids=second.department_ids + (first.department_ids[0],))
        self.assertIn("department_has_multiple_primary_owners",
                      validate_organization(divisions, (d.department_id for d in DEPARTMENTS),
                                            (h.hall_id for h in HALLS)))


if __name__ == "__main__":
    unittest.main()
