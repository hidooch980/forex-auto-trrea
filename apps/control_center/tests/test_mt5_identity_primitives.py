from __future__ import annotations

import unittest

from apps.control_center.desktop.mt5_identity_primitives import (
    canonical_account_identity_message,
    compute_account_fingerprint,
)


class Mt5IdentityPrimitiveTests(unittest.TestCase):
    def setUp(self):
        self.key = bytes(range(32))

    def test_published_deterministic_hmac_test_vector(self):
        self.assertEqual(
            compute_account_fingerprint(self.key, "Broker-Demo-01", "12345678"),
            "75d344f4a01ac8d4978bee7a32016e9298a7651a5491e1dd265e1762df7dc1e4",
        )

    def test_server_case_is_preserved_and_changes_identity(self):
        lower = compute_account_fingerprint(self.key, "broker-demo-01", "12345678")
        upper = compute_account_fingerprint(self.key, "Broker-Demo-01", "12345678")
        self.assertNotEqual(lower, upper)

    def test_length_prefix_prevents_ambiguous_concatenation(self):
        first = canonical_account_identity_message("AB1", "23")
        second = canonical_account_identity_message("AB", "123")
        self.assertNotEqual(first, second)
        self.assertIn(b"\x00\x03AB1\x00\x02", first)
        self.assertIn(b"\x00\x02AB\x00\x03", second)

    def test_rejects_short_or_wrong_type_key(self):
        for key in (b"x" * 31, "x" * 32, None):
            with self.subTest(key_type=type(key).__name__):
                with self.assertRaisesRegex(ValueError, "identity_key"):
                    compute_account_fingerprint(key, "Broker-Demo-01", "12345678")

    def test_rejects_invalid_login_without_coercion(self):
        for login in ("", " 123", "12.3", "-123", "123456789012345678901", 123):
            with self.subTest(login=login):
                with self.assertRaisesRegex(ValueError, "account_login"):
                    canonical_account_identity_message("Broker-Demo-01", login)

    def test_rejects_server_controls_and_oversize(self):
        for server in ("", "A", "Broker\nDemo", "Broker\u0085Demo", "Brøker-Demo", "x" * 129):
            with self.subTest(server=server[:20]):
                with self.assertRaises(ValueError):
                    canonical_account_identity_message(server, "12345678")


if __name__ == "__main__":
    unittest.main()
