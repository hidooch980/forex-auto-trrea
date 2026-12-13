from __future__ import annotations

import os
import unittest

from apps.control_center.desktop.windows_dpapi_key_store import (
    protect_transport_key,
    unprotect_transport_key,
)


class WindowsDpapiTransportKeyTests(unittest.TestCase):
    def test_rejects_invalid_key_lengths_before_platform_access(self):
        for key in (b"", b"x" * 31, b"x" * 65, "x" * 32, None):
            with self.subTest(key_type=type(key).__name__, length=len(key) if isinstance(key, (bytes, str)) else None):
                with self.assertRaises(ValueError):
                    protect_transport_key(key)

    def test_rejects_empty_or_wrong_type_protected_blob(self):
        for blob in (b"", b"x" * 4097, "", None):
            with self.subTest(blob_type=type(blob).__name__):
                with self.assertRaises(ValueError):
                    unprotect_transport_key(blob)

    @unittest.skipUnless(os.name == "nt", "DPAPI round-trip requires Windows")
    def test_current_user_dpapi_round_trip(self):
        key = bytes(range(32))
        protected = protect_transport_key(key)
        self.assertNotEqual(protected, key)
        self.assertEqual(unprotect_transport_key(protected), key)

    @unittest.skipUnless(os.name != "nt", "non-Windows fail-closed check")
    def test_non_windows_platform_fails_closed(self):
        with self.assertRaisesRegex(OSError, "windows_dpapi_unavailable"):
            protect_transport_key(bytes(range(32)))


if __name__ == "__main__":
    unittest.main()
