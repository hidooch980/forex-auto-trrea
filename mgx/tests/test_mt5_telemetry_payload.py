import unittest
from datetime import datetime, timedelta, timezone

from mgx.contracts.mt5_telemetry_payload import validate_mt5_telemetry_payload

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def payload():
    return {
        "schema_version": 1,
        "captured_at_utc": NOW.isoformat(),
        "account_state": {
            "balance": 10000.0,
            "equity": 10020.0,
            "margin": 500.0,
            "free_margin": 9520.0,
            "margin_level_percent": 2004.0,
            "currency": "USD",
            "leverage": 100,
            "margin_mode": "RETAIL_HEDGING",
            "trade_mode": "DEMO",
            "account_trade_allowed": True,
            "terminal_connected": True,
            "terminal_trade_allowed": True,
        },
        "positions": [{
            "ticket": 1001,
            "position_identifier": 2001,
            "symbol": "EURUSD",
            "side": "BUY",
            "volume": 0.1,
            "open_price": 1.08,
            "stop_loss": 1.07,
            "take_profit": 1.10,
            "profit": 12.5,
            "swap": -0.2,
            "magic": 63012026,
            "time_msc": 1796904000000,
        }],
        "quotes": [{
            "symbol": "EURUSD",
            "bid": 1.09,
            "ask": 1.0901,
            "last": 0.0,
            "time_msc": 1796904000000,
            "digits": 5,
            "point": 0.00001,
            "tick_size": 0.00001,
        }],
    }


class MT5TelemetryPayloadTests(unittest.TestCase):
    def validate(self, value):
        return validate_mt5_telemetry_payload(value, now=NOW)

    def test_valid_read_only_snapshot(self):
        result = self.validate(payload())
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(len(result["positions"]), 1)
        self.assertEqual(len(result["quotes"]), 1)

    def test_rejects_unknown_fields_and_account_credentials(self):
        value = payload()
        value["account_state"]["login"] = "123456"
        with self.assertRaisesRegex(ValueError, "fields_invalid"):
            self.validate(value)
        value = payload()
        value["password"] = "secret"
        with self.assertRaisesRegex(ValueError, "fields_invalid"):
            self.validate(value)

    def test_rejects_order_and_authority_fields(self):
        for key in ("orders", "execute_order", "execution_allowed", "owner_approval"):
            value = payload()
            value[key] = True
            with self.assertRaisesRegex(ValueError, "fields_invalid"):
                self.validate(value)

    def test_rejects_stale_and_future_snapshots(self):
        value = payload()
        value["captured_at_utc"] = (NOW - timedelta(seconds=121)).isoformat()
        with self.assertRaisesRegex(ValueError, "telemetry_stale"):
            self.validate(value)
        value = payload()
        value["captured_at_utc"] = (NOW + timedelta(seconds=11)).isoformat()
        with self.assertRaisesRegex(ValueError, "telemetry_timestamp_in_future"):
            self.validate(value)

    def test_rejects_non_finite_and_boolean_numeric_values(self):
        for invalid in (float("nan"), float("inf"), True):
            value = payload()
            value["account_state"]["equity"] = invalid
            with self.assertRaises(ValueError):
                self.validate(value)

    def test_rejects_invalid_account_metadata_and_permissions_types(self):
        value = payload()
        value["account_state"]["margin_mode"] = "UNKNOWN_NEW_MODE"
        with self.assertRaisesRegex(ValueError, "margin_mode_invalid"):
            self.validate(value)
        value = payload()
        value["account_state"]["terminal_connected"] = 1
        with self.assertRaisesRegex(ValueError, "must_be_boolean"):
            self.validate(value)

    def test_rejects_duplicate_or_malformed_positions(self):
        value = payload()
        value["positions"].append(dict(value["positions"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate_position_identity"):
            self.validate(value)
        value = payload()
        value["positions"][0]["volume"] = 0
        with self.assertRaisesRegex(ValueError, "must_be_positive"):
            self.validate(value)

    def test_rejects_crossed_or_duplicate_quotes(self):
        value = payload()
        value["quotes"][0]["ask"] = 1.08
        with self.assertRaisesRegex(ValueError, "crossed_quote"):
            self.validate(value)
        value = payload()
        value["quotes"].append(dict(value["quotes"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate_quote_symbol"):
            self.validate(value)


    def test_rejects_non_string_enums_and_overflowing_numbers(self):
        value = payload()
        value["account_state"]["margin_mode"] = []
        with self.assertRaisesRegex(ValueError, "margin_mode_invalid"):
            self.validate(value)
        value = payload()
        value["positions"][0]["side"] = []
        with self.assertRaisesRegex(ValueError, "side_invalid"):
            self.validate(value)
        value = payload()
        value["account_state"]["equity"] = 10 ** 10000
        with self.assertRaisesRegex(ValueError, "must_be_finite"):
            self.validate(value)
        value = payload()
        value["schema_version"] = 1.0
        with self.assertRaisesRegex(ValueError, "unsupported_telemetry_schema_version"):
            self.validate(value)


    def test_rejects_naive_clock_and_invalid_freshness_limits(self):
        value = payload()
        with self.assertRaisesRegex(ValueError, "now_must_be_timezone_aware"):
            validate_mt5_telemetry_payload(value, now=datetime(2026, 12, 10, 12, 0))
        with self.assertRaisesRegex(ValueError, "max_age_seconds_invalid"):
            validate_mt5_telemetry_payload(value, now=NOW, max_age_seconds=float("nan"))
        with self.assertRaisesRegex(ValueError, "max_future_skew_seconds_invalid"):
            validate_mt5_telemetry_payload(value, now=NOW, max_future_skew_seconds=-1)

    def test_rejects_unbounded_batches_and_invalid_time_values(self):
        value = payload()
        value["positions"] = [{}] * 501
        with self.assertRaisesRegex(ValueError, "positions_count_invalid"):
            self.validate(value)
        value = payload()
        value["quotes"][0]["time_msc"] = True
        with self.assertRaisesRegex(ValueError, "must_be_integer"):
            self.validate(value)


if __name__ == "__main__":
    unittest.main()
