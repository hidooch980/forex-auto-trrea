from __future__ import annotations

import os
import unittest

from apps.control_center.desktop.windows_peer_identity import (
    WindowsPeerIdentityError,
    inspect_windows_process,
    validate_windows_peer_process,
)


@unittest.skipUnless(os.name == "nt", "Windows process-token APIs require Windows")
class WindowsPeerIdentityTests(unittest.TestCase):
    def test_current_process_identity_is_os_derived_and_matches_exact_allowlist(self):
        observed = inspect_windows_process(os.getpid())
        self.assertEqual(observed.pid, os.getpid())
        self.assertRegex(observed.user_sid, r"^S-1-")
        self.assertTrue(os.path.isabs(observed.image_path))
        validated = validate_windows_peer_process(
            os.getpid(),
            expected_owner_sid=observed.user_sid,
            allowed_image_paths=(observed.image_path,),
        )
        self.assertEqual(validated, observed)

    def test_rejects_wrong_owner_sid(self):
        observed = inspect_windows_process(os.getpid())
        wrong_sid = "S-1-5-18" if observed.user_sid != "S-1-5-18" else "S-1-5-19"
        with self.assertRaisesRegex(WindowsPeerIdentityError, "owner_sid_mismatch"):
            validate_windows_peer_process(
                os.getpid(),
                expected_owner_sid=wrong_sid,
                allowed_image_paths=(observed.image_path,),
            )

    def test_rejects_wrong_image_path(self):
        observed = inspect_windows_process(os.getpid())
        with self.assertRaisesRegex(WindowsPeerIdentityError, "image_not_allowlisted"):
            validate_windows_peer_process(
                os.getpid(),
                expected_owner_sid=observed.user_sid,
                allowed_image_paths=(os.environ.get("WINDIR", "C:\\Windows") + "\\System32\\notepad.exe",),
            )

    def test_rejects_invalid_pid_and_allowlist_before_process_access(self):
        for pid in (0, -1, True, "123"):
            with self.subTest(pid=pid):
                with self.assertRaises(WindowsPeerIdentityError):
                    inspect_windows_process(pid)
        for allowlist in ((), [], ("",)):
            with self.subTest(allowlist=allowlist):
                with self.assertRaises(WindowsPeerIdentityError):
                    validate_windows_peer_process(
                        1, expected_owner_sid="S-1-5-21-1-2-3-1001",
                        allowed_image_paths=allowlist if isinstance(allowlist, tuple) else allowlist,
                    )


if __name__ == "__main__":
    unittest.main()
