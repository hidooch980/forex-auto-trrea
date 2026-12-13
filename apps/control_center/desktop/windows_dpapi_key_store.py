"""Windows DPAPI wrapper for the MGX local Gateway transport key.

The key is protected for the current Windows user (never LocalMachine). This
module does not generate keys, provision owner pairing, create ACLs, persist
blobs, or grant Gateway/trading authority. Callers must store the returned
opaque blob inside an owner-ACL-protected directory.
"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

_PURPOSE_ENTROPY = b"MGX:LOCAL-GATEWAY:TRANSPORT-KEY:V1\x00"
_MIN_KEY_BYTES = 32
_MAX_KEY_BYTES = 64
_MAX_PROTECTED_BLOB_BYTES = 4096
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _validate_key(key: bytes) -> None:
    if not isinstance(key, bytes) or not (_MIN_KEY_BYTES <= len(key) <= _MAX_KEY_BYTES):
        raise ValueError("gateway_transport_key_must_be_32_to_64_bytes")


def _windows_crypto():
    if os.name != "nt":
        raise OSError("windows_dpapi_unavailable")
    try:
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    except (AttributeError, OSError) as exc:
        raise OSError("windows_dpapi_api_unavailable") from exc

    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob), wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob), wintypes.LPVOID, wintypes.LPVOID,
        wintypes.DWORD, ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob), ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob), wintypes.LPVOID, wintypes.LPVOID,
        wintypes.DWORD, ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    return crypt32, kernel32


def _blob(data: bytes):
    if not data:
        raise ValueError("dpapi_input_must_not_be_empty")
    buffer = ctypes.create_string_buffer(data)
    blob = _DataBlob(
        len(data),
        ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
    )
    return buffer, blob


def _copy_and_free(output: _DataBlob, kernel32) -> bytes:
    try:
        if not output.pbData or output.cbData == 0:
            raise OSError("windows_dpapi_returned_empty_blob")
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        if output.pbData:
            kernel32.LocalFree(ctypes.cast(output.pbData, wintypes.HLOCAL))


def protect_transport_key(key: bytes) -> bytes:
    """Protect a transport key with DPAPI CurrentUser and fixed purpose entropy."""
    _validate_key(key)
    crypt32, kernel32 = _windows_crypto()
    key_buffer, key_blob = _blob(key)
    entropy_buffer, entropy_blob = _blob(_PURPOSE_ENTROPY)
    output = _DataBlob()
    ok = crypt32.CryptProtectData(
        ctypes.byref(key_blob), "Meta MGX 5 local Gateway transport key",
        ctypes.byref(entropy_blob), None, None,
        _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(output),
    )
    # Keep input buffers alive through the native call.
    _ = (key_buffer, entropy_buffer)
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptProtectData_failed")
    return _copy_and_free(output, kernel32)


def unprotect_transport_key(protected_blob: bytes) -> bytes:
    """Unprotect a CurrentUser DPAPI blob and validate the recovered key size."""
    if (
        not isinstance(protected_blob, bytes)
        or not protected_blob
        or len(protected_blob) > _MAX_PROTECTED_BLOB_BYTES
    ):
        raise ValueError("protected_gateway_key_blob_size_invalid")
    crypt32, kernel32 = _windows_crypto()
    blob_buffer, input_blob = _blob(protected_blob)
    entropy_buffer, entropy_blob = _blob(_PURPOSE_ENTROPY)
    output = _DataBlob()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(input_blob), None, ctypes.byref(entropy_blob),
        None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(output),
    )
    _ = (blob_buffer, entropy_buffer)
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptUnprotectData_failed")
    key = _copy_and_free(output, kernel32)
    _validate_key(key)
    return key
