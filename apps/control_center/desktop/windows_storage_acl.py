"""Handle-based, fail-closed Windows owner ACL controls for MGX Gateway storage.

This module only secures and verifies an already-existing local file or directory.
It does not create keys, provision pairing, persist DPAPI blobs, or authorize IPC
or trading. The final path component is opened with OPEN_REPARSE_POINT and held
open while its owner/DACL are changed and read back.
"""
from __future__ import annotations

import os
from pathlib import Path


# FILE_ALL_ACCESS from the Win32 SDK; pywin32 does not export this constant.
_FILE_ALL_ACCESS = 0x001F01FF


class WindowsAclError(RuntimeError):
    """Storage ACL could not be established or verified."""


def _win32():
    if os.name != "nt":
        raise OSError("windows_storage_acl_unavailable")
    try:
        import win32api
        import win32con
        import win32file
        import win32security
    except ImportError as exc:
        raise OSError("pywin32_storage_acl_api_unavailable") from exc
    return win32api, win32con, win32file, win32security


def _current_sid(win32api, win32con, win32security):
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
    )
    try:
        return win32security.GetTokenInformation(
            token, win32security.TokenUser
        )[0]
    finally:
        token.Close()


def _reject_reparse_components(candidate: Path, win32con) -> None:
    """Reject reparse points in the target and every existing parent component.

    This is a fail-closed preflight; it does not eliminate a hostile concurrent
    rename race in an untrusted parent directory. Callers must keep the storage
    root under an owner-controlled location and must not treat this as a
    substitute for handle-relative native path opening.
    """
    for component in (candidate, *candidate.parents):
        try:
            metadata = component.lstat()
        except OSError as exc:
            raise WindowsAclError("storage_path_component_unavailable") from exc
        attrs = getattr(metadata, "st_file_attributes", 0)
        if attrs & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
            raise WindowsAclError("storage_reparse_component_rejected")


def _normalized_windows_path(value: str) -> str:
    """Normalize a local DOS path and the equivalent extended-length form."""
    if not isinstance(value, str) or not value or "\\x00" in value:
        raise WindowsAclError("storage_final_path_invalid")
    normalized = value.replace("/", "\\")
    if normalized.casefold().startswith("\\\\?\\unc\\"):
        raise WindowsAclError("storage_final_path_must_be_local")
    if normalized.startswith("\\\\?\\"):
        normalized = normalized[4:]
    if normalized.startswith("\\\\"):
        raise WindowsAclError("storage_final_path_must_be_local")
    return os.path.normcase(os.path.normpath(normalized))
        normalized = normalized[4:]
    if normalized.startswith("\\\\\\\\"):
        raise WindowsAclError("storage_final_path_must_be_local")
    return os.path.normcase(os.path.normpath(normalized))


def _open_local_object(path: str | os.PathLike[str], *, is_directory: bool | None):
    win32api, win32con, win32file, win32security = _win32()
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise WindowsAclError("storage_path_invalid")
    if raw.startswith(("\\\\", "\\?\\", "\\.\\")):
        raise WindowsAclError("storage_path_must_be_local_drive_path")
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise WindowsAclError("storage_path_must_be_absolute")
    _reject_reparse_components(candidate, win32con)
    try:
        metadata = candidate.lstat()
    except OSError as exc:
        raise WindowsAclError("storage_path_unavailable") from exc
    actual_directory = candidate.is_dir()
    if is_directory is not None and actual_directory != is_directory:
        raise WindowsAclError("storage_object_type_mismatch")
    # These CreateFile flags are not exported consistently by win32con
    # across pywin32 releases; use the documented Win32 SDK constants.
    flags = 0x00200000  # FILE_FLAG_OPEN_REPARSE_POINT
    if actual_directory:
        flags |= 0x02000000  # FILE_FLAG_BACKUP_SEMANTICS
    access = win32con.READ_CONTROL | win32con.WRITE_DAC | win32con.WRITE_OWNER
    try:
        handle = win32file.CreateFile(
            str(candidate), access, 0, None, win32con.OPEN_EXISTING,
            flags, None,
        )
        info = win32file.GetFileInformationByHandle(handle)
        if info[0] & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
            handle.Close()
            raise WindowsAclError("storage_reparse_point_rejected")
        final_path = win32file.GetFinalPathNameByHandle(handle, 0)
        if not isinstance(final_path, str) or not final_path:
            handle.Close()
            raise WindowsAclError("storage_final_path_unavailable")
        try:
            expected_path = _normalized_windows_path(str(candidate.resolve(strict=True)))
            opened_path = _normalized_windows_path(final_path)
        except WindowsAclError:
            handle.Close()
            raise
        if opened_path != expected_path:
            handle.Close()
            raise WindowsAclError("storage_final_path_mismatch")
        return handle, actual_directory, (win32api, win32con, win32file, win32security)
    except WindowsAclError:
        raise
    except Exception as exc:
        raise WindowsAclError("storage_handle_open_or_inspection_failed") from exc


def _expected_acl(is_directory: bool, owner_sid, win32con, win32security):
    acl = win32security.ACL()
    flags = 0
    if is_directory:
        flags = win32con.OBJECT_INHERIT_ACE | win32con.CONTAINER_INHERIT_ACE
    system_sid = win32security.ConvertStringSidToSid("S-1-5-18")
    # FILE_ALL_ACCESS (Win32 SDK): STANDARD_RIGHTS_REQUIRED | SYNCHRONIZE | 0x1FF.
    full_access = 0x001F01FF
    acl.AddAccessAllowedAceEx(win32con.ACL_REVISION, flags, full_access, owner_sid)
    acl.AddAccessAllowedAceEx(win32con.ACL_REVISION, flags, full_access, system_sid)
    return acl


def _ace_signature(acl, win32con, win32security):
    entries = []
    for index in range(acl.GetAceCount()):
        ace = acl.GetAce(index)
        # pywin32 GetAce returns ACCESS_ALLOWED_ACE as
        # ((ace_type, ace_flags), access_mask, sid). Some compatible
        # implementations expose the flattened four-item representation.
        if len(ace) == 3 and isinstance(ace[0], tuple) and len(ace[0]) == 2:
            ace_type, flags = ace[0]
            mask, sid = ace[1], ace[2]
        elif len(ace) == 4:
            ace_type, flags, mask, sid = ace
        else:
            raise WindowsAclError("storage_acl_ace_shape_invalid")
        if ace_type != win32con.ACCESS_ALLOWED_ACE_TYPE:
            raise WindowsAclError(
                "storage_acl_contains_unexpected_ace:"
                f"type={ace_type!r},expected={win32con.ACCESS_ALLOWED_ACE_TYPE!r},"
                f"shape={len(ace)}"
            )
        entries.append((flags, mask, win32security.ConvertSidToStringSid(sid).casefold()))
    return tuple(entries)


def _verify_open_handle(handle, is_directory: bool, owner_sid, win32con, win32security):
    try:
        descriptor = win32security.GetSecurityInfo(
            handle, win32security.SE_FILE_OBJECT,
            win32security.OWNER_SECURITY_INFORMATION |
            win32security.DACL_SECURITY_INFORMATION,
        )
        owner = descriptor.GetSecurityDescriptorOwner()
        dacl = descriptor.GetSecurityDescriptorDacl()
        control, _revision = descriptor.GetSecurityDescriptorControl()
        if owner != owner_sid:
            raise WindowsAclError("storage_owner_sid_mismatch")
        if dacl is None:
            raise WindowsAclError("storage_null_dacl_rejected")
        if not (control & win32security.SE_DACL_PROTECTED):
            raise WindowsAclError("storage_dacl_inheritance_not_protected")
        expected_flags = 0
        if is_directory:
            expected_flags = win32con.OBJECT_INHERIT_ACE | win32con.CONTAINER_INHERIT_ACE
        expected = {
            (expected_flags, _FILE_ALL_ACCESS,
             win32security.ConvertSidToStringSid(owner_sid).casefold()),
            (expected_flags, _FILE_ALL_ACCESS, "s-1-5-18"),
        }
        actual = set(_ace_signature(dacl, win32con, win32security))
        if len(actual) != 2 or actual != expected:
            raise WindowsAclError("storage_dacl_not_exact_owner_and_system")
        return True
    except WindowsAclError:
        raise
    except Exception as exc:
        raise WindowsAclError("storage_acl_verification_failed") from exc


def secure_and_verify_windows_storage_acl(
    path: str | os.PathLike[str], *, is_directory: bool | None = None
) -> dict[str, str | bool]:
    """Apply exact owner+SYSTEM DACL to an existing local object and verify by handle.

    The current interactive Windows user becomes owner. No key material is read
    or written. Any API or verification failure raises and callers must fail closed.
    """
    handle, actual_directory, apis = _open_local_object(path, is_directory=is_directory)
    win32api, win32con, win32file, win32security = apis
    try:
        owner_sid = _current_sid(win32api, win32con, win32security)
        acl = _expected_acl(actual_directory, owner_sid, win32con, win32security)
        win32security.SetSecurityInfo(
            handle, win32security.SE_FILE_OBJECT,
            win32security.OWNER_SECURITY_INFORMATION |
            win32security.DACL_SECURITY_INFORMATION |
            win32security.PROTECTED_DACL_SECURITY_INFORMATION,
            owner_sid, None, acl, None,
        )
        _verify_open_handle(handle, actual_directory, owner_sid, win32con, win32security)
        return {
            "verified": True,
            "owner_sid": win32security.ConvertSidToStringSid(owner_sid),
            "object_type": "directory" if actual_directory else "file",
        }
    except WindowsAclError:
        raise
    except Exception as exc:
        raise WindowsAclError("storage_acl_apply_failed") from exc
    finally:
        handle.Close()


def verify_windows_storage_acl(
    path: str | os.PathLike[str], *, is_directory: bool | None = None
) -> dict[str, str | bool]:
    """Verify exact current-user+SYSTEM DACL without modifying the object."""
    handle, actual_directory, apis = _open_local_object(path, is_directory=is_directory)
    win32api, win32con, win32file, win32security = apis
    try:
        owner_sid = _current_sid(win32api, win32con, win32security)
        _verify_open_handle(handle, actual_directory, owner_sid, win32con, win32security)
        return {
            "verified": True,
            "owner_sid": win32security.ConvertSidToStringSid(owner_sid),
            "object_type": "directory" if actual_directory else "file",
        }
    finally:
        handle.Close()
