"""Deterministic metadata-only tests; all fixtures are synthetic, not market data."""
import unittest

from mgx.registry import AssetRecord, RegistryValidationError, validate_asset, validate_snapshot


class RegistryTests(unittest.TestCase):
    def fx(self, **overrides):
        data = dict(
            asset_id="test:fx:EURUSD", asset_class="forex",
            canonical_symbol="EURUSD", provider="TEST_FIXTURE",
            provider_symbol="EURUSD.demo", venue="TEST_ONLY",
            as_of="2026-01-01T00:00:00Z", base="EUR", quote="USD",
            source="synthetic_test_fixture",
        )
        data.update(overrides)
        return AssetRecord(**data)

    def crypto(self, **overrides):
        data = dict(
            asset_id="test:crypto:example", asset_class="crypto",
            canonical_symbol="EXAMPLE", provider="TEST_FIXTURE",
            provider_symbol="EXAMPLEUSDT.demo", venue="TEST_ONLY",
            as_of="2026-01-01T00:00:00Z", network="testnet",
            contract_address="test-contract-001", rank=1,
            source="synthetic_test_fixture",
        )
        data.update(overrides)
        return AssetRecord(**data)

    def test_accepts_valid_fx_metadata(self):
        self.assertEqual(len(validate_snapshot([self.fx()])), 1)

    def test_rejects_missing_crypto_contract_identity(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot([self.crypto(contract_address=None)])

    def test_rejects_duplicate_asset_identity_case_insensitively(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot([self.fx(), self.fx(asset_id="TEST:FX:EURUSD", provider_symbol="EURUSDx")])

    def test_rejects_duplicate_provider_instrument(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot([self.fx(), self.fx(asset_id="test:fx:other")])

    def test_rejects_naive_timestamp(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot([self.fx(as_of="2026-01-01T00:00:00")])

    def test_rejects_non_utc_timestamp(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot([self.fx(as_of="2026-01-01T03:30:00+03:30")])

    def test_rejects_same_base_and_quote(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot([self.fx(base="EUR", quote="EUR", canonical_symbol="EUREUR")])

    def test_top_100_must_be_complete_and_ranked(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot([self.crypto()], expected_crypto_count=100)

    def test_quarantined_crypto_does_not_count_toward_top_n(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot(
                [self.crypto(status="quarantined", rank=None)],
                expected_crypto_count=1,
            )

    def test_rejects_rank_boolean(self):
        with self.assertRaises(RegistryValidationError):
            validate_asset(self.crypto(rank=True))

    def test_rejects_blank_network(self):
        with self.assertRaises(RegistryValidationError):
            validate_asset(self.crypto(network=" "))

    def test_rejects_bad_evm_contract(self):
        with self.assertRaises(RegistryValidationError):
            validate_asset(self.crypto(network="ethereum", contract_address="0x1234"))

    def test_rejects_non_record_without_internal_error(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot([{"asset_id": "not-an-AssetRecord"}])

    def test_rejects_non_string_symbol_without_type_error(self):
        with self.assertRaises(RegistryValidationError):
            validate_asset(self.fx(canonical_symbol=123))

    def test_rejects_unknown_fields(self):
        with self.assertRaises(RegistryValidationError):
            AssetRecord.from_mapping({**self.fx().__dict__, "is_real_price": True})

    def test_rejects_invalid_expected_count(self):
        with self.assertRaises(RegistryValidationError):
            validate_snapshot([self.fx()], expected_crypto_count=True)


if __name__ == "__main__":
    unittest.main()
