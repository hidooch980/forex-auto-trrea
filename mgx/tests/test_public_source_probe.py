import unittest
from unittest.mock import patch

from mgx import public_source_probe as probe


class PublicSourceProbeTests(unittest.TestCase):
    def test_network_policy_is_vpn_neutral_and_never_ip_geolocates(self):
        self.assertFalse(probe.NETWORK_ACCESS_POLICY["vpn_detection_enabled"])
        self.assertFalse(probe.NETWORK_ACCESS_POLICY["ip_geolocation_enabled"])
        self.assertFalse(probe.NETWORK_ACCESS_POLICY["country_based_access_blocking_enabled"])
        self.assertTrue(probe.NETWORK_ACCESS_POLICY["uses_system_network_routing"])

    @patch("mgx.public_source_probe._get_json")
    def test_world_bank_normalizes_single_observation(self, get_json):
        get_json.return_value = [{}, [{
            "date": "2024", "value": 28750000000000,
        }]]
        result = probe.probe_world_bank()
        self.assertEqual(result["source_id"], "world_bank")
        self.assertEqual(result["category"], "macro")
        self.assertEqual(result["observed_period"], "2024")
        self.assertEqual(result["value"], 28750000000000)

    @patch("mgx.public_source_probe._get_json")
    def test_gdelt_limits_and_normalizes_article_metadata(self, get_json):
        get_json.return_value = {"articles": [{
            "title": "Central bank update", "url": "https://example.test/a",
            "domain": "example.test", "language": "English",
            "sourceCountry": "US", "seendate": "20261211120000",
        }]}
        result = probe.probe_gdelt()
        self.assertEqual(result["source_id"], "gdelt")
        self.assertEqual(result["record_count"], 1)
        self.assertEqual(result["articles"][0]["source_country"], "US")

    @patch("mgx.public_source_probe._get_json")
    def test_ecb_normalizes_latest_observation(self, get_json):
        get_json.return_value = {
            "data": {
                "dataSets": [{
                    "series": {
                        "0:0:0:0:0": {"observations": {"0": [1.17]}}
                    }
                }],
                "structure": {
                    "dimensions": {
                        "observation": [{
                            "id": "TIME_PERIOD",
                            "values": [{"id": "2026-12-10"}],
                        }]
                    }
                },
            }
        }
        result = probe.probe_ecb()
        self.assertEqual(result["source_id"], "ecb")
        self.assertEqual(result["observed_period"], "2026-12-10")
        self.assertEqual(result["value"], 1.17)
        self.assertEqual(result["category"], "macro")

    @patch("mgx.public_source_probe._get_json")
    def test_cftc_tff_validates_latest_official_row_without_ingesting(self, get_json):
        from urllib.parse import parse_qs, urlsplit
        row = {
            "market_and_exchange_names": "EURO FX - CHICAGO MERCANTILE EXCHANGE",
            "report_date_as_yyyy_mm_dd": "2026-12-01T00:00:00.000",
        }
        numeric_fields = (
            "open_interest_all", "dealer_positions_long_all",
            "dealer_positions_short_all", "dealer_positions_spread_all",
            "asset_mgr_positions_long", "asset_mgr_positions_short",
            "asset_mgr_positions_spread", "lev_money_positions_long",
            "lev_money_positions_short", "lev_money_positions_spread",
            "other_rept_positions_long", "other_rept_positions_short",
            "other_rept_positions_spread", "nonrept_positions_long_all",
            "nonrept_positions_short_all",
        )
        row.update({field: "123" for field in numeric_fields})
        get_json.return_value = [row]
        result = probe.probe_cftc_tff()
        self.assertEqual(result["source_id"], "cftc")
        self.assertEqual(result["dataset_id"], "gpe5-46if")
        self.assertEqual(result["report_date"], "2026-12-01")
        self.assertEqual(result["open_interest"], 123)
        query = parse_qs(urlsplit(get_json.call_args.args[0]).query)
        self.assertEqual(query["$limit"], ["1"])
        self.assertIn("report_date_as_yyyy_mm_dd DESC", query["$order"])

    @patch("mgx.public_source_probe._get_json")
    def test_cftc_rejects_incomplete_row(self, get_json):
        get_json.return_value = [{
            "market_and_exchange_names": "EURO FX",
            "report_date_as_yyyy_mm_dd": "2026-12-01T00:00:00.000",
        }]
        with self.assertRaisesRegex(probe.SourceProbeError, "omitted required"):
            probe.probe_cftc_tff()

    @patch("mgx.public_source_probe._get_json")
    def test_each_source_failure_is_isolated_and_report_is_non_trading(self, get_json):
        get_json.side_effect = probe.SourceProbeError("offline")
        report = probe.run_public_source_probes()
        self.assertFalse(report["execution_allowed"])
        self.assertEqual(report["network_access_policy"], probe.NETWORK_ACCESS_POLICY)
        self.assertEqual(report["connectivity_scope"], "probe_execution_environment_only")
        self.assertTrue(report["does_not_establish_user_device_reachability"])
        self.assertTrue(report["does_not_promote_sources_or_ingest_market_data"])
        self.assertEqual(report["summary"]["success"], 0)
        self.assertEqual(report["summary"]["failed"], 4)
        self.assertFalse(report["summary"]["registry_promoted"])
        self.assertFalse(report["summary"]["ingested_into_research"])

    @patch("mgx.public_source_probe.urllib.request.urlopen")
    def test_response_size_limit_is_enforced(self, urlopen):
        class Response:
            status = 200
            headers = {"Content-Type": "application/json"}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, size):
                return b"x" * size

        urlopen.return_value = Response()
        with self.assertRaisesRegex(probe.SourceProbeError, "size limit"):
            probe._get_json("https://api.example.test/data")


if __name__ == "__main__":
    unittest.main()
