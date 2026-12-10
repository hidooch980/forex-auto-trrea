from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apps.control_center.desktop.windows_storage_acl import (
    WindowsAclError,
    _normalized_windows_path,
    secure_and_verify_windows_storage_acl,
    verify_windows_storage_acl,
)


class WindowsStorageAclTests(unittest.TestCase):
    def test_normalizes_extended_length_path_to_same_local_dos_path(self):
        ordinary = _normalized_windows_path(r"C:\\MGX\\Gateway\\keys\\device.dpapi")
        extended = _normalized_windows_path(r"\\\\?\\C:\\MGX\\Gateway\\keys\\device.dpapi")
        self.assertEqual(ordinary, extended)

    def test_rejects_unc_and_invalid_final_paths(self):
        for path in (r"\\\\server\\share\\key.dpapi", "", "bad\\x00path"):
            with self.subTest(path=path):
                with self.assertRaises(WindowsAclError):
                    _normalized_windows_path(path)

    @unittest.skipUnless(os.name == "nt", "Windows security APIs require Windows")
    def test_owner_only_directory_acl_is_applied_and_read_back(self):
        with tempfile.TemporaryDirectory() as root:
            result = secure_and_verify_windows_storage_acl(root, is_directory=True)
            self.assertTrue(result["verified"])
            self.assertEqual(result["object_type"], "directory")
            self.assertTrue(verify_windows_storage_acl(root, is_directory=True)["verified"])

    @unittest.skipUnless(os.name == "nt", "Windows security APIs require Windows")
    def test_owner_only_file_acl_is_applied_and_read_back(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "transport-key.dpapi"
            target.write_bytes(b"opaque-test-blob")
            result = secure_and_verify_windows_storage_acl(target, is_directory=False)
            self.assertTrue(result["verified"])
            self.assertEqual(result["object_type"], "file")

    @unittest.skipUnless(os.name == "nt", "Windows security APIs require Windows")
    def test_reparse_point_is_rejected(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as other:
            link = Path(root) / "linked"
            try:
                os.symlink(other, link, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Runner does not permit creating directory symlinks")
            with self.assertRaisesRegex(WindowsAclError, "reparse_(?:point|component)_rejected"):
                secure_and_verify_windows_storage_acl(link, is_directory=True)

    @unittest.skipUnless(os.name == "nt", "Windows security APIs require Windows")
    def test_reparse_parent_component_is_rejected(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as other:
            target = Path(other) / "storage"
            target.mkdir()
            linked_parent = Path(root) / "linked-parent"
            try:
                os.symlink(other, linked_parent, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Runner does not permit creating directory symlinks")
            candidate = linked_parent / "storage"
            with self.assertRaisesRegex(WindowsAclError, "reparse_component_rejected"):
                secure_and_verify_windows_storage_acl(candidate, is_directory=True)

    def test_non_windows_fails_closed(self):
        if os.name == "nt":
            self.skipTest("Non-Windows behavior only")
        with self.assertRaisesRegex(OSError, "windows_storage_acl_unavailable"):
            verify_windows_storage_acl(Path.cwd(), is_directory=True)

    def test_relative_path_rejected_before_native_calls(self):
        if os.name != "nt":
            self.skipTest("Windows path validation")
        with self.assertRaisesRegex(WindowsAclError, "must_be_absolute"):
            secure_and_verify_windows_storage_acl("relative-folder", is_directory=True)


if __name__ == "__main__":
    unittest.main()
