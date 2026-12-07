from __future__ import annotations

import unittest
from copy import deepcopy

from mgx.stage1_config import Stage1ConfigError, validate_stage1_config


def disabled_provider(provider_id="fx-vendor"):
    return {
        "provider_id": provider_id,
        "enabled": False,
        "source_status": "REGISTERED_UNVERIFIED",
        "rights_verified": False,
        "endpoint_host": None,
        "credential_env": None,
    }


def base_config():
    return {
        "mode": "RESEARCH_ONLY",
        "broker_access": False,
        "order_routing": False,
        "ea_bridge": False,
        "market_data": [disabled_provider()],
        "news_data": [disabled_provider("news-vendor")],
        "allowed_egress_hosts": [],
    }


class Stage1ConfigTests(unittest.TestCase):
    def test_disabled_default_config_is_accepted(self):
        result = validate_stage1_config(base_config())
        self.assertEqual(result.mode, "RESEARCH_ONLY")
        self.assertFalse(result.broker_access)
        self.assertFalse(result.order_routing)
        self.assertFalse(result.ea_bridge)
        self.assertFalse(result.market_data[0].enabled)

    def test_unknown_root_key_is_rejected(self):
        config = base_config()
        config["broker_password"] = "never-accept"
        with self.assertRaisesRegex(Stage1ConfigError, "unknown_keys"):
            validate_stage1_config(config)

    def test_broker_access_cannot_be_enabled(self):
        config = base_config()
        config["broker_access"] = True
        with self.assertRaisesRegex(Stage1ConfigError, "broker_access_must_remain_disabled"):
            validate_stage1_config(config)

    def test_order_routing_cannot_be_enabled(self):
        config = base_config()
        config["order_routing"] = True
        with self.assertRaisesRegex(Stage1ConfigError, "order_routing_must_remain_disabled"):
            validate_stage1_config(config)

    def test_ea_bridge_cannot_be_enabled(self):
        config = base_config()
        config["ea_bridge"] = True
        with self.assertRaisesRegex(Stage1ConfigError, "ea_bridge_must_remain_disabled"):
            validate_stage1_config(config)

    def test_enabled_provider_requires_review_and_rights(self):
        config = base_config()
        config["allowed_egress_hosts"] = ["feed.example.com"]
        config["market_data"][0].update({
            "enabled": True,
            "endpoint_host": "feed.example.com",
            "credential_env": "MGX_FX_API_KEY",
        })
        with self.assertRaisesRegex(Stage1ConfigError, "reviewed_source"):
            validate_stage1_config(config)

    def test_enabled_provider_requires_allowlisted_host_and_env_reference(self):
        config = base_config()
        config["allowed_egress_hosts"] = ["feed.example.com"]
        config["market_data"][0].update({
            "enabled": True,
            "source_status": "REVIEWED",
            "rights_verified": True,
            "endpoint_host": "feed.example.com",
            "credential_env": "MGX_FX_API_KEY",
        })
        result = validate_stage1_config(config)
        self.assertTrue(result.market_data[0].enabled)
        self.assertEqual(result.market_data[0].credential_env, "MGX_FX_API_KEY")

    def test_unallowlisted_host_is_rejected(self):
        config = base_config()
        config["market_data"][0].update({
            "enabled": True, "source_status": "REVIEWED",
            "rights_verified": True, "endpoint_host": "other.example.com",
            "credential_env": "MGX_FX_API_KEY",
        })
        with self.assertRaisesRegex(Stage1ConfigError, "not_allowlisted"):
            validate_stage1_config(config)

    def test_raw_secret_is_not_accepted_as_credential_reference(self):
        config = base_config()
        config["allowed_egress_hosts"] = ["feed.example.com"]
        config["market_data"][0].update({
            "enabled": True, "source_status": "REVIEWED",
            "rights_verified": True, "endpoint_host": "feed.example.com",
            "credential_env": "sk_live_super_secret",
        })
        with self.assertRaisesRegex(Stage1ConfigError, "environment_variable_name"):
            validate_stage1_config(config)

    def test_ip_literal_and_noncanonical_host_are_rejected(self):
        config = base_config()
        config["allowed_egress_hosts"] = ["127.0.0.1"]
        with self.assertRaisesRegex(Stage1ConfigError, "ip_literal_forbidden"):
            validate_stage1_config(config)
        config = base_config()
        config["allowed_egress_hosts"] = ["https://feed.example.com"]
        with self.assertRaisesRegex(Stage1ConfigError, "canonical_hostname"):
            validate_stage1_config(config)

    def test_duplicate_provider_ids_are_rejected(self):
        config = base_config()
        config["market_data"] = [disabled_provider(), disabled_provider()]
        with self.assertRaisesRegex(Stage1ConfigError, "provider_ids_must_be_unique"):
            validate_stage1_config(config)

    def test_duplicate_allowlist_hosts_are_rejected(self):
        config = base_config()
        config["allowed_egress_hosts"] = ["feed.example.com", "feed.example.com"]
        with self.assertRaisesRegex(Stage1ConfigError, "must_be_unique"):
            validate_stage1_config(config)

    def test_wrong_mode_is_rejected(self):
        config = base_config()
        config["mode"] = "LIVE"
        with self.assertRaisesRegex(Stage1ConfigError, "mode_must_be_RESEARCH_ONLY"):
            validate_stage1_config(config)


if __name__ == "__main__":
    unittest.main()
