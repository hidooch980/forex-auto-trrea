import unittest
from unittest.mock import patch

from mgx import public_source_probe as probe


class PublicSourceProbeTests(unittest.TestCase):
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
    def test_each_source_failure_is_isolated_and_report_is_non_trading(self, get_json):
        get_json.side_effect = probe.SourceProbeError("offline")
        report = probe.run_public_source_probes()
        self.assertFalse(report["execution_allowed"])
        self.assertEqual(report["summary"]["success"], 0)
        self.assertEqual(report["summary"]["failed"], 3)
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
