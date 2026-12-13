import unittest

from mgx.capability_adapters import create_mgx_core
from mgx.crypto_asset_capability_adapters import CryptoAssetResearchContext, build_crypto_asset_capabilities
from mgx.orchestrator import ResearchRequest
from mgx.think_tank import Stance

ASOF = "2026-12-11T12:00:00Z"


def context(**changes):
    values = dict(
        registry_record_id="registry-row-17",
        canonical_asset_id="asset:ethereum:0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        network_id="eip155:1",
        contract_address="0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        dataset_id="crypto-dataset-2026-12-11",
        source_ids=("source:registry",),
        evidence_ids=("evidence:asset-identity",),
        protocol_source_ids=("source:protocol-docs",),
        venue_ids=("venue:operator-snapshot",),
        as_of_utc=ASOF,
        symbol="EXAMPLE",
    )
    values.update(changes)
    return CryptoAssetResearchContext(**values)


def request(**changes):
    values = dict(
        request_id="crypto-req-1",
        instrument_id="EXAMPLE",
        hall_id="H02",
        as_of_utc=ASOF,
        required_departments=("D08",),
        minimum_evidence_packets=1,
        crypto_asset_context=context(),
    )
    values.update(changes)
    return ResearchRequest(**values)


class CryptoAssetCapabilityTests(unittest.TestCase):
    def test_valid_identity_enters_single_core_as_research_only(self):
        bindings = build_crypto_asset_capabilities()
        self.assertEqual(len(bindings), 1)
        result = create_mgx_core().run_research(request())
        self.assertNotIn("crypto_asset_identity_and_protocol_research", result.failed_capabilities)
        self.assertEqual(result.dossier.packet_count, 1)
        packet = bindings[0].run(request())
        self.assertEqual(packet.department_id, "D08")
        self.assertEqual(packet.specialist_role_id, "T09")
        self.assertEqual(packet.stance, Stance.NO_VIEW)
        self.assertEqual(packet.quality_status, "PASS")
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_missing_context_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "context_missing"):
            build_crypto_asset_capabilities()[0].run(request(crypto_asset_context=None))

    def test_ticker_only_identity_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "contract_address_invalid"):
            build_crypto_asset_capabilities()[0].run(
                request(crypto_asset_context=context(contract_address=""))
            )

    def test_malformed_evm_contract_address_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "evm_network_or_contract_format_invalid"):
            build_crypto_asset_capabilities()[0].run(
                request(crypto_asset_context=context(contract_address="0xabc12345"))
            )

    def test_unsupported_network_namespace_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "network_namespace_unsupported"):
            build_crypto_asset_capabilities()[0].run(
                request(crypto_asset_context=context(network_id="unknown-chain:1"))
            )

    def test_invalid_concentration_snapshot_identifier_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "concentration_snapshot_id_invalid"):
            build_crypto_asset_capabilities()[0].run(
                request(crypto_asset_context=context(
                    concentration_snapshot_id="bad snapshot", top_10_holder_share=0.4
                ))
            )

    def test_asof_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "asof_mismatch"):
            build_crypto_asset_capabilities()[0].run(
                request(crypto_asset_context=context(as_of_utc="2026-12-10T12:00:00Z"))
            )

    def test_missing_source_or_protocol_evidence_is_rejected(self):
        for changes, expected in (
            ({"source_ids": ()}, "source_ids_missing"),
            ({"evidence_ids": ()}, "evidence_ids_missing"),
            ({"protocol_source_ids": ()}, "protocol_sources_missing"),
            ({"venue_ids": ()}, "venue_provenance_missing"),
        ):
            with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, expected):
                build_crypto_asset_capabilities()[0].run(
                    request(crypto_asset_context=context(**changes))
                )

    def test_duplicate_provenance_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "source_ids_invalid"):
            build_crypto_asset_capabilities()[0].run(
                request(crypto_asset_context=context(source_ids=("source:a", "source:a")))
            )

    def test_invalid_concentration_value_or_snapshot_pair_is_rejected(self):
        for changes, expected in (
            ({"top_10_holder_share": 1.2, "concentration_snapshot_id": "snap-1"}, "holder_share_invalid"),
            ({"top_10_holder_share": 0.5}, "snapshot_id_missing"),
            ({"concentration_snapshot_id": "snap-1"}, "value_missing"),
        ):
            with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, expected):
                build_crypto_asset_capabilities()[0].run(
                    request(crypto_asset_context=context(**changes))
                )

    def test_packet_explicitly_disclaims_chain_and_venue_verification(self):
        packet = build_crypto_asset_capabilities()[0].run(request())
        self.assertTrue(any("not_independently_verified_on_chain" in item for item in packet.limitations))
        self.assertTrue(any("not_verified_listings_or_liquidity" in item for item in packet.limitations))
        self.assertTrue(any("human_review_required" in item for item in packet.limitations))

    def test_concentration_snapshot_is_retained_in_deterministic_evidence(self):
        ctx = context(concentration_snapshot_id="holders-snapshot-1", top_10_holder_share=0.42)
        first = build_crypto_asset_capabilities()[0].run(request(crypto_asset_context=ctx))
        second = build_crypto_asset_capabilities()[0].run(request(crypto_asset_context=ctx))
        self.assertEqual(first.evidence_ids, second.evidence_ids)
        self.assertIn("evidence:asset-identity", first.evidence_ids)


if __name__ == "__main__":
    unittest.main()
