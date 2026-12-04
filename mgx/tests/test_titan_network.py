import unittest

from mgx.titan_network import (
    AGENT_ROLE_BLUEPRINTS,
    DEBATE_ROLES,
    INSTRUMENT_COUNCIL_SEATS,
    build_research_network,
    network_capacity_summary,
)


class TitanNetworkTests(unittest.TestCase):
    def test_role_blueprints_are_unique_and_not_live_agents(self):
        ids = [role.role_id for role in AGENT_ROLE_BLUEPRINTS]
        self.assertEqual(len(ids), 36)
        self.assertEqual(len(ids), len(set(ids)))
        for role in AGENT_ROLE_BLUEPRINTS:
            self.assertIn("approve_live_orders", role.prohibited_actions)
            self.assertIn("override_independent_veto", role.prohibited_actions)

    def test_network_scales_from_registry_instruments(self):
        network = build_research_network(
            currencies=("USD", "EUR", "JPY"),
            instruments=(
                ("EURUSD", "FOREX"),
                ("GBPUSD", "FOREX"),
                ("XAUUSD", "COMMODITY"),
            ),
        )
        summary = network_capacity_summary(network)
        self.assertEqual(summary["currency_councils"], 3)
        self.assertEqual(summary["instrument_councils"], 3)
        self.assertEqual(summary["shared_councils"], 10)
        self.assertEqual(summary["total_council_assignments"], 16)
        self.assertEqual(summary["instrument_council_seats"], 11)
        self.assertEqual(summary["council_seat_slots"], 16 * 11)
        self.assertEqual(summary["debate_roles_per_run"], len(DEBATE_ROLES))
        self.assertEqual(summary["potential_role_slots"], 36 + 16 * 11 + 4)
        self.assertEqual(len({row.council_id for row in network}), len(network))
        self.assertTrue(all(len(row.seats) == len(INSTRUMENT_COUNCIL_SEATS) for row in network))

    def test_duplicate_canonical_instruments_collapse(self):
        network = build_research_network(
            currencies=("usd", "USD"),
            instruments=(("EURUSD", "FOREX"), ("eurusd", "forex")),
        )
        self.assertEqual(sum(row.scope_type == "currency" for row in network), 1)
        self.assertEqual(sum(row.scope_type == "instrument" for row in network), 1)

    def test_invalid_identifiers_fail_closed(self):
        with self.assertRaises(ValueError):
            build_research_network(currencies=("!!!",), instruments=())
        with self.assertRaises(ValueError):
            build_research_network(currencies=("EURO",), instruments=())


if __name__ == "__main__":
    unittest.main()
