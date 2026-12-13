"""Bounded framing codec for the proposed read-only local MGX Gateway protocol.

This module handles bytes only. It opens no pipe/socket, performs no I/O, does
not authenticate a peer, and cannot authorize or execute trading operations.
"""
from __future__ import annotations

import json
import math
from typing import Any

HEADER_SIZE = 4
DEFAULT_MAX_FRAME_BYTES = 1024 * 1024


class GatewayFrameError(ValueError):
    """Malformed, oversized, or truncated local Gateway frame."""


def _reject_constant(value: str) -> None:
    raise GatewayFrameError("non_finite_json_number")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise GatewayFrameError("duplicate_json_key")
        result[key] = value
    return result


def _validate_json_value(value: Any) -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise GatewayFrameError("non_finite_json_number")
        return
    if isinstance(value, list):
        for item in value:
            _validate_json_value(item)
        return
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise GatewayFrameError("json_object_keys_must_be_strings")
        for item in value.values():
            _validate_json_value(item)
        return
    raise GatewayFrameError("unsupported_json_value")


def encode_gateway_frame(message: dict[str, Any], *,
                         max_frame_bytes: int = DEFAULT_MAX_FRAME_BYTES) -> bytes:
    """Encode one JSON object as a 4-byte big-endian length plus UTF-8 body."""
    if (not isinstance(max_frame_bytes, int) or isinstance(max_frame_bytes, bool)
            or max_frame_bytes < 1 or max_frame_bytes > 0xFFFFFFFF):
        raise GatewayFrameError("max_frame_bytes_invalid")
    if not isinstance(message, dict):
        raise GatewayFrameError("message_must_be_object")
    try:
        _validate_json_value(message)
    except RecursionError as exc:
        raise GatewayFrameError("json_nesting_too_deep") from exc
    try:
        body = json.dumps(
            message, ensure_ascii=False, allow_nan=False,
            separators=(",", ":"), sort_keys=True,
        ).encode("utf-8", errors="strict")
    except (TypeError, ValueError, UnicodeEncodeError, RecursionError) as exc:
        raise GatewayFrameError("message_json_encoding_failed") from exc
    if not body:
        raise GatewayFrameError("empty_frame")
    if len(body) > max_frame_bytes:
        raise GatewayFrameError("frame_too_large")
    return len(body).to_bytes(HEADER_SIZE, "big") + body


class GatewayFrameDecoder:
    """Incremental bounded decoder; supports partial chunks and multiple frames.

    Any protocol error poisons the decoder. Callers must discard the connection
    and decoder rather than trying to resynchronize on untrusted bytes.
    """

    def __init__(self, *, max_frame_bytes: int = DEFAULT_MAX_FRAME_BYTES):
        if (not isinstance(max_frame_bytes, int) or isinstance(max_frame_bytes, bool)
                or max_frame_bytes < 1 or max_frame_bytes > 0xFFFFFFFF):
            raise GatewayFrameError("max_frame_bytes_invalid")
        self.max_frame_bytes = max_frame_bytes
        self._buffer = bytearray()
        self._expected_length: int | None = None
        self._failed = False

    def _fail(self, reason: str) -> None:
        self._failed = True
        self._buffer.clear()
        self._expected_length = None
        raise GatewayFrameError(reason)

    def _decode_body(self, body: bytes) -> dict[str, Any]:
        try:
            text = body.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            self._fail("invalid_utf8")
        try:
            value = json.loads(
                text, object_pairs_hook=_unique_object,
                parse_constant=_reject_constant,
            )
        except GatewayFrameError:
            self._failed = True
            self._buffer.clear()
            self._expected_length = None
            raise
        except (json.JSONDecodeError, RecursionError, ValueError) as exc:
            self._fail("invalid_json")
        if not isinstance(value, dict):
            self._fail("json_root_must_be_object")
        try:
            _validate_json_value(value)
        except GatewayFrameError as exc:
            self._failed = True
            self._buffer.clear()
            self._expected_length = None
            raise
        except RecursionError as exc:
            self._fail("json_nesting_too_deep")
        return value

    def feed(self, chunk: bytes | bytearray | memoryview) -> list[dict[str, Any]]:
        """Consume any chunk of bytes and return all complete JSON objects."""
        if self._failed:
            raise GatewayFrameError("decoder_failed_discard_connection")
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            self._fail("chunk_must_be_bytes")
        view = memoryview(chunk).cast("B")
        offset = 0
        messages: list[dict[str, Any]] = []
        while offset < len(view):
            if self._expected_length is None:
                needed = HEADER_SIZE - len(self._buffer)
                take = min(needed, len(view) - offset)
                self._buffer.extend(view[offset:offset + take])
                offset += take
                if len(self._buffer) < HEADER_SIZE:
                    continue
                length = int.from_bytes(self._buffer, "big")
                self._buffer.clear()
                if length == 0:
                    self._fail("empty_frame")
                if length > self.max_frame_bytes:
                    self._fail("frame_too_large")
                self._expected_length = length

            needed = self._expected_length - len(self._buffer)
            take = min(needed, len(view) - offset)
            self._buffer.extend(view[offset:offset + take])
            offset += take
            if len(self._buffer) == self._expected_length:
                body = bytes(self._buffer)
                self._buffer.clear()
                self._expected_length = None
                messages.append(self._decode_body(body))
        return messages

    def finish(self) -> None:
        """Signal EOF; reject a partial header or body instead of accepting it."""
        if self._failed:
            raise GatewayFrameError("decoder_failed_discard_connection")
        if self._buffer or self._expected_length is not None:
            self._fail("truncated_frame")
