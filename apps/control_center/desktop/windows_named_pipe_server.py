"""Windows-only local Named Pipe security boundary for MGX Gateway.

This module owns pipe creation, remote-client rejection, bounded connection
waits, and thread impersonation. Protocol framing is supplied by
mgx.contracts.local_gateway_frame; this module never accepts identity claims
from a client frame. It grants no trading authority.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import os
import re
import time
from ctypes import wintypes
from dataclasses import dataclass
import hashlib

from .windows_peer_identity import (
    WindowsPeerIdentityError,
    _token_sid,
    _windows_apis,
    get_named_pipe_client_pid,
    inspect_windows_process,
    open_windows_process_identity,
)
from mgx.contracts.gateway_challenge_store import GatewayChallengeError

# Win32 constants
PIPE_ACCESS_DUPLEX = 0x00000003
FILE_FLAG_OVERLAPPED = 0x40000000
PIPE_TYPE_BYTE = 0x00000000
PIPE_READMODE_BYTE = 0x00000000
PIPE_WAIT = 0x00000000
PIPE_REJECT_REMOTE_CLIENTS = 0x00000008
ERROR_IO_PENDING = 997
ERROR_PIPE_CONNECTED = 535
ERROR_OPERATION_ABORTED = 995
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
INFINITE = 0xFFFFFFFF
TOKEN_QUERY = 0x0008
SECURITY_DESCRIPTOR_REVISION = 1
MAX_PIPE_BUFFER = 64 * 1024


class NamedPipeServerError(RuntimeError):
    """The local MGX pipe could not be created or safely used."""


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", wintypes.LPVOID),
        ("bInheritHandle", wintypes.BOOL),
    ]


class _Overlapped(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_size_t),
        ("InternalHigh", ctypes.c_size_t),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


@dataclass(frozen=True)
class AuthenticatedPipePeer:
    pid: int
    owner_sid: str
    image_path: str
    process_creation_time: int = 0
    image_sha256: str = ""


def _api():
    if os.name != "nt":
        raise OSError("mgx_named_pipe_requires_windows")
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
    except (AttributeError, OSError) as exc:
        raise NamedPipeServerError("windows_pipe_api_unavailable") from exc

    k32.CreateNamedPipeW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(_SecurityAttributes),
    ]
    k32.CreateNamedPipeW.restype = wintypes.HANDLE
    k32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateEventW.restype = wintypes.HANDLE
    k32.ConnectNamedPipe.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Overlapped)]
    k32.ConnectNamedPipe.restype = wintypes.BOOL
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.GetOverlappedResult.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(_Overlapped),
        ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
    ]
    k32.GetOverlappedResult.restype = wintypes.BOOL
    k32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Overlapped)]
    k32.CancelIoEx.restype = wintypes.BOOL
    k32.DisconnectNamedPipe.argtypes = [wintypes.HANDLE]
    k32.DisconnectNamedPipe.restype = wintypes.BOOL
    k32.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_Overlapped)]
    k32.ReadFile.restype = wintypes.BOOL
    k32.WriteFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_Overlapped)]
    k32.WriteFile.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    k32.GetCurrentThread.argtypes = []
    k32.GetCurrentThread.restype = wintypes.HANDLE
    k32.LocalFree.argtypes = [wintypes.HLOCAL]
    k32.LocalFree.restype = wintypes.HLOCAL
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.DWORD),
    ]
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
    adv.ImpersonateNamedPipeClient.argtypes = [wintypes.HANDLE]
    adv.ImpersonateNamedPipeClient.restype = wintypes.BOOL
    adv.RevertToSelf.argtypes = []
    adv.RevertToSelf.restype = wintypes.BOOL
    adv.OpenThreadToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    adv.OpenThreadToken.restype = wintypes.BOOL
    adv.GetTokenInformation.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    ]
    adv.GetTokenInformation.restype = wintypes.BOOL
    adv.ConvertSidToStringSidW.argtypes = [
        wintypes.LPVOID, ctypes.POINTER(wintypes.LPWSTR),
    ]
    adv.ConvertSidToStringSidW.restype = wintypes.BOOL
    return k32, adv


class _ByHandleFileInformation(ctypes.Structure):
    _fields_ = [
        ("dwFileAttributes", wintypes.DWORD),
        ("ftCreationTime", wintypes.FILETIME),
        ("ftLastAccessTime", wintypes.FILETIME),
        ("ftLastWriteTime", wintypes.FILETIME),
        ("dwVolumeSerialNumber", wintypes.DWORD),
        ("nFileSizeHigh", wintypes.DWORD),
        ("nFileSizeLow", wintypes.DWORD),
        ("nNumberOfLinks", wintypes.DWORD),
        ("nFileIndexHigh", wintypes.DWORD),
        ("nFileIndexLow", wintypes.DWORD),
    ]


def _hash_image_with_locked_handle(k32, image_path: str) -> str:
    """Hash a local image through a held, non-write/non-delete-shared file handle."""
    k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.GetFileType.argtypes = [wintypes.HANDLE]
    k32.GetFileType.restype = wintypes.DWORD
    k32.GetFileInformationByHandle.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(_ByHandleFileInformation),
    ]
    k32.GetFileInformationByHandle.restype = wintypes.BOOL
    k32.ReadFile.argtypes = [
        wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    k32.ReadFile.restype = wintypes.BOOL
    handle = k32.CreateFileW(
        image_path, 0x80000000, 0x00000001, None, 3, 0x00200000 | 0x00000080, None
    )
    if handle == wintypes.HANDLE(-1).value or not handle:
        raise NamedPipeServerError("pipe_peer_image_handle_open_failed")
    try:
        if k32.GetFileType(handle) != 1:
            raise NamedPipeServerError("pipe_peer_image_not_disk_file")
        info = _ByHandleFileInformation()
        if not k32.GetFileInformationByHandle(handle, ctypes.byref(info)):
            raise NamedPipeServerError("pipe_peer_image_file_identity_unavailable")
        if info.dwFileAttributes & (0x00000400 | 0x00000010):
            raise NamedPipeServerError("pipe_peer_image_reparse_or_directory_rejected")
        digest = hashlib.sha256()
        while True:
            chunk = (ctypes.c_ubyte * (1024 * 1024))()
            received = wintypes.DWORD(0)
            if not k32.ReadFile(handle, chunk, len(chunk), ctypes.byref(received), None):
                raise NamedPipeServerError("pipe_peer_image_hash_read_failed")
            if received.value == 0:
                break
            digest.update(bytes(chunk[:received.value]))
        return digest.hexdigest()
    finally:
        k32.CloseHandle(handle)


class WindowsNamedPipeServer:
    """Single-instance, owner-SID-only local pipe with bounded connect wait."""

    def __init__(self, pipe_name: str, owner_sid: str, *, buffer_bytes: int = 64 * 1024):
        if os.name != "nt":
            raise NamedPipeServerError("mgx_named_pipe_requires_windows")
        if not isinstance(pipe_name, str) or not re.fullmatch(r"\\\\\.\\pipe\\MGX-[A-Za-z0-9._-]{1,80}", pipe_name):
            raise NamedPipeServerError("pipe_name_not_in_mgx_local_namespace")
        if not isinstance(owner_sid, str) or not re.fullmatch(r"S-1-(?:[0-9]+-){1,14}[0-9]+", owner_sid, re.IGNORECASE):
            raise NamedPipeServerError("owner_sid_invalid")
        if isinstance(buffer_bytes, bool) or not isinstance(buffer_bytes, int) or not 1024 <= buffer_bytes <= MAX_PIPE_BUFFER:
            raise NamedPipeServerError("pipe_buffer_size_invalid")
        self.pipe_name = pipe_name
        self.owner_sid = owner_sid
        self.buffer_bytes = buffer_bytes
        self._handle = None
        self._security_descriptor = None
        self._poisoned = False
        self._k32, self._adv = _api()

    def create(self) -> None:
        if self._poisoned:
            raise NamedPipeServerError("pipe_server_thread_poisoned")
        if self._handle:
            raise NamedPipeServerError("pipe_already_created")
        descriptor = wintypes.LPVOID()
        size = wintypes.DWORD(0)
        # Protected DACL: only the configured owner SID receives GENERIC_ALL.
        sddl = f"D:P(A;;GA;;;{self.owner_sid})"
        if not self._adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, SECURITY_DESCRIPTOR_REVISION, ctypes.byref(descriptor), ctypes.byref(size)
        ):
            raise NamedPipeServerError("pipe_security_descriptor_creation_failed")
        attrs = _SecurityAttributes(
            ctypes.sizeof(_SecurityAttributes), descriptor, False
        )
        mode = PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS
        handle = self._k32.CreateNamedPipeW(
            self.pipe_name, PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED, mode, 1,
            self.buffer_bytes, self.buffer_bytes, 0, ctypes.byref(attrs),
        )
        if handle == wintypes.HANDLE(-1).value or not handle:
            self._k32.LocalFree(descriptor)
            raise NamedPipeServerError("pipe_creation_failed")
        self._handle = handle
        self._security_descriptor = descriptor

    def connect(self, timeout_ms: int) -> bool:
        if self._poisoned:
            raise NamedPipeServerError("pipe_server_thread_poisoned")
        if not self._handle:
            raise NamedPipeServerError("pipe_not_created")
        if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int) or not 1 <= timeout_ms <= 120_000:
            raise NamedPipeServerError("pipe_connect_timeout_invalid")
        event = self._k32.CreateEventW(None, True, False, None)
        if not event:
            raise NamedPipeServerError("pipe_connect_event_failed")
        ov = _Overlapped()
        ov.hEvent = event
        try:
            ok = self._k32.ConnectNamedPipe(self._handle, ctypes.byref(ov))
            if ok:
                return True
            error = ctypes.get_last_error()
            if error == ERROR_PIPE_CONNECTED:
                return True
            if error != ERROR_IO_PENDING:
                raise NamedPipeServerError("pipe_connect_failed")
            waited = self._k32.WaitForSingleObject(event, timeout_ms)
            if waited == WAIT_TIMEOUT:
                self._k32.CancelIoEx(self._handle, ctypes.byref(ov))
                # Drain cancellation before the OVERLAPPED/event storage leaves scope.
                transferred = wintypes.DWORD(0)
                self._k32.GetOverlappedResult(self._handle, ctypes.byref(ov), ctypes.byref(transferred), True)
                return False
            if waited != WAIT_OBJECT_0:
                self._k32.CancelIoEx(self._handle, ctypes.byref(ov))
                raise NamedPipeServerError("pipe_connect_wait_failed")
            transferred = wintypes.DWORD(0)
            if not self._k32.GetOverlappedResult(
                self._handle, ctypes.byref(ov), ctypes.byref(transferred), False
            ):
                error = ctypes.get_last_error()
                if error == ERROR_OPERATION_ABORTED:
                    return False
                raise NamedPipeServerError("pipe_connect_completion_failed")
            return True
        finally:
            self._k32.CloseHandle(event)

    @contextmanager
    def authenticated_peer(
        self, expected_owner_sid: str, allowed_image_paths: tuple[str, ...],
        allowed_image_sha256: tuple[str, ...] = (),
    ):
        """Authenticate the connected client, then revert before host work.

        The client token is used only to read the pipe client's SID. Challenge
        Store access, key resolution and all subsequent host callbacks execute
        after RevertToSelf. The process HANDLE remains open across the yielded
        authenticated operation to pin the process object.
        """
        if self._poisoned:
            raise NamedPipeServerError("pipe_server_thread_poisoned")
        if not self._handle:
            raise NamedPipeServerError("pipe_not_created")

        pid = get_named_pipe_client_pid(self._handle)
        try:
            process_context = open_windows_process_identity(pid)
            with process_context as (process, creation_time):
                if get_named_pipe_client_pid(self._handle) != pid:
                    raise NamedPipeServerError("pipe_peer_pid_changed_during_binding")
                if process.user_sid.casefold() != expected_owner_sid.casefold():
                    raise NamedPipeServerError("pipe_process_token_sid_mismatch")
                if not isinstance(allowed_image_paths, tuple) or not allowed_image_paths:
                    raise NamedPipeServerError("pipe_image_allowlist_invalid")
                from .windows_peer_identity import _canonical_local_image
                allowed_paths = {_canonical_local_image(path) for path in allowed_image_paths}
                if _canonical_local_image(process.image_path) not in allowed_paths:
                    raise NamedPipeServerError("pipe_peer_image_not_allowlisted")

                token = wintypes.HANDLE()
                impersonated = False
                try:
                    if not self._adv.ImpersonateNamedPipeClient(self._handle):
                        raise NamedPipeServerError("pipe_client_impersonation_failed")
                    impersonated = True
                    thread = self._k32.GetCurrentThread()
                    if not self._adv.OpenThreadToken(
                        thread, TOKEN_QUERY, True, ctypes.byref(token)
                    ):
                        raise NamedPipeServerError("pipe_client_thread_token_unavailable")
                    sid = _token_sid(token, self._k32, self._adv)
                    if sid.casefold() != expected_owner_sid.casefold():
                        raise NamedPipeServerError("pipe_client_owner_sid_mismatch")
                    if get_named_pipe_client_pid(self._handle) != pid:
                        raise NamedPipeServerError("pipe_peer_pid_changed_during_impersonation")
                finally:
                    if token:
                        self._k32.CloseHandle(token)
                    if impersonated and not self._adv.RevertToSelf():
                        self._poisoned = True
                        self.close()
                        raise NamedPipeServerError(
                            "pipe_revert_to_self_failed_thread_must_retire"
                        )

                if not isinstance(allowed_image_sha256, tuple) or not allowed_image_sha256:
                    raise NamedPipeServerError("pipe_image_sha256_allowlist_required")
                if any(
                    not isinstance(item, str) or len(item) != 64
                    or any(ch not in "0123456789abcdefABCDEF" for ch in item)
                    for item in allowed_image_sha256
                ):
                    raise NamedPipeServerError("pipe_image_sha256_allowlist_invalid")
                image_hash = _hash_image_with_locked_handle(self._k32, process.image_path)
                normalized_hashes = {item.casefold() for item in allowed_image_sha256}
                if image_hash.casefold() not in normalized_hashes:
                    raise NamedPipeServerError("pipe_peer_image_hash_mismatch")

                yield AuthenticatedPipePeer(
                    pid, sid, process.image_path, creation_time, image_hash
                )
        except WindowsPeerIdentityError as exc:
            raise NamedPipeServerError("pipe_peer_identity_validation_failed") from exc

    def _transfer_exact(self, payload, *, write: bool, timeout_ms: int) -> bytes:
        if self._poisoned:
            raise NamedPipeServerError("pipe_server_thread_poisoned")
        if not self._handle:
            raise NamedPipeServerError("pipe_not_created")
        if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int) or not 1 <= timeout_ms <= 120_000:
            raise NamedPipeServerError("pipe_io_timeout_invalid")
        total = len(payload) if write else payload
        if isinstance(total, bool) or not isinstance(total, int) or total < 0 or total > self.buffer_bytes:
            raise NamedPipeServerError("pipe_io_length_invalid")
        output = bytearray() if not write else None
        offset = 0
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        while offset < total:
            event = self._k32.CreateEventW(None, True, False, None)
            if not event:
                raise NamedPipeServerError("pipe_io_event_failed")
            ov = _Overlapped()
            ov.hEvent = event
            chunk_len = min(total - offset, self.buffer_bytes)
            if write:
                chunk = (ctypes.c_ubyte * chunk_len).from_buffer_copy(payload[offset:offset + chunk_len])
                ok = self._k32.WriteFile(self._handle, chunk, chunk_len, None, ctypes.byref(ov))
            else:
                chunk = (ctypes.c_ubyte * chunk_len)()
                ok = self._k32.ReadFile(self._handle, chunk, chunk_len, None, ctypes.byref(ov))
            try:
                if not ok:
                    error = ctypes.get_last_error()
                    if error != ERROR_IO_PENDING:
                        raise NamedPipeServerError("pipe_write_failed" if write else "pipe_read_failed")
                    remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
                    if time.monotonic() >= deadline:
                        self._k32.CancelIoEx(self._handle, ctypes.byref(ov))
                        transferred = wintypes.DWORD(0)
                        self._k32.GetOverlappedResult(self._handle, ctypes.byref(ov), ctypes.byref(transferred), True)
                        raise NamedPipeServerError("pipe_write_timeout" if write else "pipe_read_timeout")
                    waited = self._k32.WaitForSingleObject(event, remaining_ms)
                    if waited == WAIT_TIMEOUT:
                        self._k32.CancelIoEx(self._handle, ctypes.byref(ov))
                        transferred = wintypes.DWORD(0)
                        self._k32.GetOverlappedResult(self._handle, ctypes.byref(ov), ctypes.byref(transferred), True)
                        raise NamedPipeServerError("pipe_write_timeout" if write else "pipe_read_timeout")
                    if waited != WAIT_OBJECT_0:
                        self._k32.CancelIoEx(self._handle, ctypes.byref(ov))
                        transferred = wintypes.DWORD(0)
                        self._k32.GetOverlappedResult(self._handle, ctypes.byref(ov), ctypes.byref(transferred), True)
                        raise NamedPipeServerError("pipe_io_wait_failed")
                transferred = wintypes.DWORD(0)
                if not self._k32.GetOverlappedResult(self._handle, ctypes.byref(ov), ctypes.byref(transferred), True):
                    raise NamedPipeServerError("pipe_io_completion_failed")
                if transferred.value <= 0 or transferred.value > chunk_len:
                    raise NamedPipeServerError("pipe_io_zero_or_invalid_transfer")
                if write:
                    offset += transferred.value
                else:
                    output.extend(bytes(chunk[:transferred.value]))
                    offset += transferred.value
            finally:
                self._k32.CloseHandle(event)
        return b"" if write else bytes(output)

    def read_frame(self, *, timeout_ms: int = 5000, max_frame_bytes: int = 64 * 1024) -> dict:
        from mgx.contracts.local_gateway_frame import GatewayFrameDecoder, GatewayFrameError
        if isinstance(max_frame_bytes, bool) or not isinstance(max_frame_bytes, int) or not 1 <= max_frame_bytes <= self.buffer_bytes:
            raise NamedPipeServerError("pipe_frame_limit_invalid")
        try:
            header = self._transfer_exact(4, write=False, timeout_ms=timeout_ms)
            length = int.from_bytes(header, "big")
            if length <= 0 or length > max_frame_bytes:
                raise NamedPipeServerError("pipe_frame_size_rejected")
            body = self._transfer_exact(length, write=False, timeout_ms=timeout_ms)
            decoder = GatewayFrameDecoder(max_frame_bytes=max_frame_bytes)
            messages = decoder.feed(header + body)
            decoder.finish()
            if len(messages) != 1:
                raise NamedPipeServerError("pipe_frame_count_invalid")
            return messages[0]
        except (GatewayFrameError, NamedPipeServerError):
            self.disconnect()
            raise

    def write_frame(self, message: dict, *, timeout_ms: int = 5000, max_frame_bytes: int = 64 * 1024) -> None:
        from mgx.contracts.local_gateway_frame import encode_gateway_frame, GatewayFrameError
        try:
            frame = encode_gateway_frame(message, max_frame_bytes=max_frame_bytes)
            if len(frame) - 4 > self.buffer_bytes:
                raise NamedPipeServerError("pipe_frame_size_rejected")
            self._transfer_exact(frame, write=True, timeout_ms=timeout_ms)
        except (GatewayFrameError, NamedPipeServerError):
            self.disconnect()
            raise

    def serve_challenge_once(
        self, store, *, expected_owner_sid: str,
        allowed_image_paths: tuple[str, ...], key_resolver,
        allowed_image_sha256: tuple[str, ...] = (),
        read_timeout_ms: int = 5000, write_timeout_ms: int = 5000,
        max_frame_bytes: int = 64 * 1024,
    ) -> dict:
        """One request/response cycle. Any framing/auth failure closes the connection."""
        try:
            frame = self.read_frame(timeout_ms=read_timeout_ms, max_frame_bytes=max_frame_bytes)
            result = self.consume_authenticated_challenge(
                store, frame, expected_owner_sid=expected_owner_sid,
                allowed_image_paths=allowed_image_paths, key_resolver=key_resolver,
                allowed_image_sha256=allowed_image_sha256,
            )
            self.write_frame(result, timeout_ms=write_timeout_ms, max_frame_bytes=max_frame_bytes)
            return result
        except Exception:
            self.disconnect()
            raise

    def consume_authenticated_challenge(
        self, store, frame: dict, *, expected_owner_sid: str,
        allowed_image_paths: tuple[str, ...], key_resolver,
        allowed_image_sha256: tuple[str, ...] = (),
    ) -> dict[str, object]:
        """Consume a challenge using OS-authenticated peer identity, not frame claims."""
        if not isinstance(frame, dict):
            raise NamedPipeServerError("gateway_handshake_frame_invalid")
        required = (
            "challenge_id", "server_nonce", "client_nonce", "proof",
            "session_id", "device_id", "key_id", "identity_epoch",
            "terminal_instance_id",
        )
        if any(not isinstance(frame.get(key), str) or not frame[key] for key in required):
            raise NamedPipeServerError("gateway_handshake_fields_invalid")
        with self.authenticated_peer(expected_owner_sid, allowed_image_paths, allowed_image_sha256) as peer:
            try:
                return store.consume_challenge(
                    challenge_id=frame["challenge_id"],
                    server_nonce=frame["server_nonce"],
                    client_nonce=frame["client_nonce"],
                    proof=frame["proof"],
                    session_id=frame["session_id"],
                    device_id=frame["device_id"],
                    key_id=frame["key_id"],
                    identity_epoch=frame["identity_epoch"],
                    terminal_instance_id=frame["terminal_instance_id"],
                    # These values are deliberately overwritten from OS state.
                    owner_sid=peer.owner_sid,
                    process_image_identity="sha256:" + peer.image_sha256,
                    key_resolver=key_resolver,
                )
            except GatewayChallengeError:
                raise
            except Exception as exc:
                raise NamedPipeServerError("gateway_challenge_store_failed_closed") from exc

    def serve_one_connection(
        self, store, *, connect_timeout_ms: int,
        expected_owner_sid: str, allowed_image_paths: tuple[str, ...],
        allowed_image_sha256: tuple[str, ...], key_resolver,
        read_timeout_ms: int = 5000, write_timeout_ms: int = 5000,
        max_frame_bytes: int = 64 * 1024,
    ) -> bool:
        """Accept exactly one client, process one challenge, then recreate the pipe.

        Returns False only when no client connected before the deadline. The
        server instance is recreated after both success and failure so no
        connection state or decoder state is reused.
        """
        if not self._handle:
            self.create()
        connected = False
        try:
            connected = self.connect(connect_timeout_ms)
            if not connected:
                return False
            self.serve_challenge_once(
                store, expected_owner_sid=expected_owner_sid,
                allowed_image_paths=allowed_image_paths,
                allowed_image_sha256=allowed_image_sha256,
                key_resolver=key_resolver,
                read_timeout_ms=read_timeout_ms,
                write_timeout_ms=write_timeout_ms,
                max_frame_bytes=max_frame_bytes,
            )
            return True
        finally:
            self.close()
            # Never recreate a pipe after a failed RevertToSelf: this worker
            # context is poisoned and must be retired by its service supervisor.
            if not self._poisoned:
                self.create()

    def cancel_pending_io(self) -> None:
        """Cancel every overlapped operation on this pipe handle, if any."""
        if self._handle:
            # ERROR_NOT_FOUND means no matching pending operation; both this
            # and a concurrently completed operation are harmless during close.
            self._k32.CancelIoEx(self._handle, None)

    def disconnect(self) -> None:
        if self._handle:
            self._k32.DisconnectNamedPipe(self._handle)

    def close(self) -> None:
        if self._handle:
            self.cancel_pending_io()
            self.disconnect()
            self._k32.CloseHandle(self._handle)
            self._handle = None
        if self._security_descriptor:
            self._k32.LocalFree(self._security_descriptor)
            self._security_descriptor = None

    def __enter__(self):
        self.create()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False
