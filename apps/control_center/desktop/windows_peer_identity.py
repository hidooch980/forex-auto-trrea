"""Windows OS-derived peer process identity checks for the future local Gateway.

This module does not create a named pipe, authenticate messages, bind an MT5
terminal/account, or grant trading authority. Callers must obtain the PID from
the OS named-pipe client API, never from an untrusted frame.
"""
from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import re
from ctypes import wintypes

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_ERROR_INSUFFICIENT_BUFFER = 122
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
_SID_PATTERN = re.compile(r"^S-1-(?:[0-9]+-){1,14}[0-9]+$", re.IGNORECASE)


class WindowsPeerIdentityError(ValueError):
    """The OS process identity could not be established or did not match."""


@dataclass(frozen=True)
class WindowsProcessIdentity:
    pid: int
    user_sid: str
    image_path: str


class _SidAndAttributes(ctypes.Structure):
    _fields_ = [("Sid", wintypes.LPVOID), ("Attributes", wintypes.DWORD)]


class _TokenUser(ctypes.Structure):
    _fields_ = [("User", _SidAndAttributes)]


def _windows_apis():
    if os.name != "nt":
        raise OSError("windows_process_identity_unavailable")
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    except (AttributeError, OSError) as exc:
        raise OSError("windows_process_identity_api_unavailable") from exc

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcessToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)
    ]
    kernel32.OpenProcessToken.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    kernel32.GetNamedPipeClientProcessId.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)
    ]
    kernel32.GetNamedPipeClientProcessId.restype = wintypes.BOOL
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME)]
    kernel32.GetProcessTimes.restype = wintypes.BOOL

    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID,
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.ConvertSidToStringSidW.argtypes = [
        wintypes.LPVOID, ctypes.POINTER(wintypes.LPWSTR)
    ]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    return kernel32, advapi32


def _token_sid(token, kernel32, advapi32) -> str:
    required = wintypes.DWORD(0)
    ctypes.set_last_error(0)
    advapi32.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(required))
    if ctypes.get_last_error() != _ERROR_INSUFFICIENT_BUFFER or required.value <= 0:
        raise OSError(ctypes.get_last_error(), "windows_token_user_size_failed")
    buffer = ctypes.create_string_buffer(required.value)
    if not advapi32.GetTokenInformation(
        token, _TOKEN_USER, buffer, required.value, ctypes.byref(required)
    ):
        raise OSError(ctypes.get_last_error(), "windows_token_user_read_failed")
    token_user = ctypes.cast(buffer, ctypes.POINTER(_TokenUser)).contents
    sid_text = wintypes.LPWSTR()
    if not advapi32.ConvertSidToStringSidW(token_user.User.Sid, ctypes.byref(sid_text)):
        raise OSError(ctypes.get_last_error(), "windows_sid_conversion_failed")
    try:
        return sid_text.value
    finally:
        kernel32.LocalFree(ctypes.cast(sid_text, wintypes.HLOCAL))


def _image_path(process, kernel32) -> str:
    capacity = 32768
    buffer = ctypes.create_unicode_buffer(capacity)
    size = wintypes.DWORD(capacity)
    if not kernel32.QueryFullProcessImageNameW(
        process, 0, buffer, ctypes.byref(size)
    ):
        raise OSError(ctypes.get_last_error(), "windows_process_image_query_failed")
    if size.value <= 0 or size.value >= capacity:
        raise WindowsPeerIdentityError("windows_process_image_path_invalid")
    return buffer.value


@contextmanager
def open_windows_process_identity(pid: int):
    """Hold a process HANDLE while reading token, image path and creation time."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0 or pid > 0xFFFFFFFF:
        raise WindowsPeerIdentityError("windows_peer_pid_invalid")
    kernel32, advapi32 = _windows_apis()
    process = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        raise OSError(ctypes.get_last_error(), "windows_peer_process_open_failed")
    token = wintypes.HANDLE()
    try:
        if not kernel32.OpenProcessToken(process, _TOKEN_QUERY, ctypes.byref(token)):
            raise OSError(ctypes.get_last_error(), "windows_peer_token_open_failed")
        try:
            sid = _token_sid(token, kernel32, advapi32)
        finally:
            kernel32.CloseHandle(token)
        image = _image_path(process, kernel32)
        creation = wintypes.FILETIME()
        exit_time = wintypes.FILETIME()
        kernel_time = wintypes.FILETIME()
        user_time = wintypes.FILETIME()
        if not kernel32.GetProcessTimes(
            process, ctypes.byref(creation), ctypes.byref(exit_time),
            ctypes.byref(kernel_time), ctypes.byref(user_time)
        ):
            raise OSError(ctypes.get_last_error(), "windows_peer_creation_time_unavailable")
        creation_ticks = (creation.dwHighDateTime << 32) | creation.dwLowDateTime
        yield WindowsProcessIdentity(pid=pid, user_sid=sid, image_path=image), int(creation_ticks)
    finally:
        kernel32.CloseHandle(process)


def inspect_windows_process(pid: int) -> WindowsProcessIdentity:
    """Return a process identity snapshot; use open_windows_process_identity to pin lifetime."""
    with open_windows_process_identity(pid) as (identity, _creation_time):
        return identity


def _query_named_pipe_client_pid(pipe_handle, kernel32) -> int:
    """Read the connected client PID from a Windows pipe handle, never a frame."""
    if isinstance(pipe_handle, bool):
        raise WindowsPeerIdentityError("windows_named_pipe_handle_invalid")
    if isinstance(pipe_handle, int):
        handle_value = pipe_handle
    else:
        handle_value = getattr(pipe_handle, "value", None)
    if not isinstance(handle_value, int) or handle_value <= 0:
        raise WindowsPeerIdentityError("windows_named_pipe_handle_invalid")
    client_pid = wintypes.ULONG(0)
    clear_last_error = getattr(ctypes, "set_last_error", None)
    if clear_last_error is not None:
        clear_last_error(0)
    if not kernel32.GetNamedPipeClientProcessId(
        wintypes.HANDLE(handle_value), ctypes.byref(client_pid)
    ):
        raise OSError(
            ctypes.get_last_error(), "windows_named_pipe_client_pid_query_failed"
        )
    if client_pid.value <= 0:
        raise WindowsPeerIdentityError("windows_named_pipe_client_pid_invalid")
    return int(client_pid.value)


def get_named_pipe_client_pid(pipe_handle) -> int:
    """Return the OS-reported client PID for an already-connected pipe handle.

    The caller must pass the server-side handle returned by CreateNamedPipeW
    after a successful ConnectNamedPipe. A PID in a protocol frame is never
    an acceptable substitute.
    """
    kernel32, _ = _windows_apis()
    return _query_named_pipe_client_pid(pipe_handle, kernel32)


def validate_windows_named_pipe_peer(
    pipe_handle, *, expected_owner_sid: str, allowed_image_paths: tuple[str, ...]
) -> WindowsProcessIdentity:
    """Bind process validation to the PID reported by the connected pipe handle.

    This closes the caller-supplied-PID gap at the API boundary. It does not by
    itself implement a pipe server/ACL, client-token impersonation, signer
    verification, or eliminate the PID-exit/reuse race; those remain explicit
    integration gates for the host.
    """
    client_pid = get_named_pipe_client_pid(pipe_handle)
    return validate_windows_peer_process(
        client_pid,
        expected_owner_sid=expected_owner_sid,
        allowed_image_paths=allowed_image_paths,
    )


def _canonical_local_image(path: str) -> str:
    if not isinstance(path, str) or not path or "\x00" in path:
        raise WindowsPeerIdentityError("windows_allowed_image_path_invalid")
    try:
        source = Path(path)
        source_metadata = source.lstat()
        if getattr(source_metadata, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT:
            raise WindowsPeerIdentityError("windows_allowed_image_reparse_point_rejected")
        candidate = source.resolve(strict=True)
        metadata = candidate.stat()
    except WindowsPeerIdentityError:
        raise
    except (OSError, RuntimeError) as exc:
        raise WindowsPeerIdentityError("windows_allowed_image_path_unavailable") from exc
    if not candidate.is_file():
        raise WindowsPeerIdentityError("windows_allowed_image_not_regular_file")
    if getattr(metadata, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT:
        raise WindowsPeerIdentityError("windows_allowed_image_reparse_point_rejected")
    resolved = str(candidate)
    if resolved.startswith("\\\\"):
        raise WindowsPeerIdentityError("windows_allowed_image_must_be_local")
    return os.path.normcase(resolved)


def validate_windows_peer_process(
    pid: int, *, expected_owner_sid: str, allowed_image_paths: tuple[str, ...]
) -> WindowsProcessIdentity:
    """Require exact OS token SID and exact canonical executable path allowlist."""
    if not isinstance(expected_owner_sid, str) or not _SID_PATTERN.fullmatch(expected_owner_sid):
        raise WindowsPeerIdentityError("windows_expected_owner_sid_invalid")
    if not isinstance(allowed_image_paths, tuple) or not allowed_image_paths:
        raise WindowsPeerIdentityError("windows_image_allowlist_invalid")
    allowed = {_canonical_local_image(item) for item in allowed_image_paths}
    observed = inspect_windows_process(pid)
    if observed.user_sid.casefold() != expected_owner_sid.casefold():
        raise WindowsPeerIdentityError("windows_peer_owner_sid_mismatch")
    try:
        observed_path = _canonical_local_image(observed.image_path)
    except WindowsPeerIdentityError as exc:
        raise WindowsPeerIdentityError("windows_peer_image_identity_invalid") from exc
    if observed_path not in allowed:
        raise WindowsPeerIdentityError("windows_peer_image_not_allowlisted")
    return observed
