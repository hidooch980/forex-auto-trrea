from __future__ import annotations

import ctypes
import os
import unittest
from unittest.mock import patch
from ctypes import wintypes

from apps.control_center.desktop.windows_peer_identity import (
    WindowsPeerIdentityError,
    _query_named_pipe_client_pid,
    validate_windows_named_pipe_peer,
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


class NamedPipeClientPidBindingTests(unittest.TestCase):
    def test_reads_pid_from_pipe_handle_output_parameter(self):
        class FakeKernel32:
            def __init__(self):
                self.seen_handle = None

            def GetNamedPipeClientProcessId(self, handle, output_pid):
                self.seen_handle = handle.value
                ctypes.cast(
                    output_pid, ctypes.POINTER(wintypes.ULONG)
                ).contents.value = 4242
                return 1

        kernel32 = FakeKernel32()
        self.assertEqual(_query_named_pipe_client_pid(77, kernel32), 4242)
        self.assertEqual(kernel32.seen_handle, 77)

    def test_named_pipe_validator_uses_os_pid_not_caller_pid(self):
        identity = object()
        with patch(
            "apps.control_center.desktop.windows_peer_identity.get_named_pipe_client_pid",
            return_value=4242,
        ) as pid_source, patch(
            "apps.control_center.desktop.windows_peer_identity.validate_windows_peer_process",
            return_value=identity,
        ) as validator:
            result = validate_windows_named_pipe_peer(
                77, expected_owner_sid="S-1-5-21-1-2-3-1001",
                allowed_image_paths=("C:\\\\MGX\\\\Meta_MGX_5.exe",),
            )
        self.assertIs(result, identity)
        pid_source.assert_called_once_with(77)
        validator.assert_called_once_with(
            4242,
            expected_owner_sid="S-1-5-21-1-2-3-1001",
            allowed_image_paths=("C:\\\\MGX\\\\Meta_MGX_5.exe",),
        )

    def test_rejects_null_or_invalid_pipe_handles_before_api_call(self):
        class MustNotBeCalled:
            def GetNamedPipeClientProcessId(self, handle, output_pid):
                raise AssertionError("Windows API must not be called")

        for handle in (None, 0, -1, True, "77"):
            with self.subTest(handle=handle):
                with self.assertRaises(WindowsPeerIdentityError):
                    _query_named_pipe_client_pid(handle, MustNotBeCalled())


if __name__ == "__main__":
    unittest.main()
