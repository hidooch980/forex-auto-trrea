"""Mutual-TLS JSON transport with client-certificate pinning and strict bounds.

This is a transport primitive, not a daemon manager or data provider. The supplied
handler must authenticate application messages (e.g. Ed25519 MGX envelopes).
No automatic retries are performed because requests may be single-use.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import re
import ssl
import threading
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler, HTTPSHandler, Request, build_opener,
)


_ROUTE = "/v1/mgx/analysis"
_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("non-finite JSON number is not permitted")


def _json_bytes(value) -> bytes:
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("payload must be finite JSON data") from exc


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class MutualTLSJSONServer:
    """Threaded HTTPS endpoint requiring CA-valid and explicitly pinned clients."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        server_certificate: str,
        server_private_key: str,
        client_ca_certificate: str,
        allowed_client_sha256: frozenset[str],
        handler,
        max_request_bytes: int = 1_048_576,
        max_response_bytes: int = 1_048_576,
        socket_timeout_seconds: int = 10,
        max_concurrent_requests: int = 16,
    ) -> None:
        if not isinstance(host, str) or not host.strip():
            raise ValueError("host must be non-empty text")
        if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
            raise ValueError("port must be between 0 and 65535")
        if not callable(handler):
            raise TypeError("handler callback is required")
        if not isinstance(allowed_client_sha256, frozenset) or not allowed_client_sha256:
            raise ValueError("allowed_client_sha256 must be a non-empty frozenset")
        if any(not isinstance(item, str) or not _FINGERPRINT.fullmatch(item)
               for item in allowed_client_sha256):
            raise ValueError("client fingerprints must be lowercase SHA-256 hex")
        for name, value in (
            ("max_request_bytes", max_request_bytes),
            ("max_response_bytes", max_response_bytes),
            ("socket_timeout_seconds", socket_timeout_seconds),
            ("max_concurrent_requests", max_concurrent_requests),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if max_request_bytes > 16 * 1024 * 1024 or max_response_bytes > 16 * 1024 * 1024:
            raise ValueError("transport message limits may not exceed 16 MiB")
        if socket_timeout_seconds > 120 or max_concurrent_requests > 256:
            raise ValueError("socket timeout or concurrency limit exceeds safe bounds")
        self._handler = handler
        self._allowed_clients = allowed_client_sha256
        self._max_request_bytes = max_request_bytes
        self._max_response_bytes = max_response_bytes
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_cert_chain(server_certificate, server_private_key)
        context.load_verify_locations(cafile=client_ca_certificate)

        outer = self
        concurrency_limit = threading.BoundedSemaphore(max_concurrent_requests)

        class Server(ThreadingHTTPServer):
            allow_reuse_address = True
            daemon_threads = True
            request_queue_size = 16

            def process_request(self, request, client_address):
                if not concurrency_limit.acquire(blocking=False):
                    self.shutdown_request(request)
                    return
                try:
                    super().process_request(request, client_address)
                except Exception:
                    concurrency_limit.release()
                    raise

            def process_request_thread(self, request, client_address):
                try:
                    super().process_request_thread(request, client_address)
                finally:
                    concurrency_limit.release()

            def get_request(self):
                # Never perform the TLS handshake in the accept loop. A peer
                # that opens TCP and withholds its TLS handshake must not block
                # the server from accepting other clients.
                raw_socket, address = super().get_request()
                raw_socket.settimeout(socket_timeout_seconds)
                return raw_socket, address

            def process_request_thread(self, request, client_address):
                try:
                    try:
                        secured = context.wrap_socket(request, server_side=True)
                    except (ssl.SSLError, OSError):
                        self.shutdown_request(request)
                        return
                    super().process_request_thread(secured, client_address)
                finally:
                    concurrency_limit.release()

        class RequestHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"
            server_version = "ASI-MTLS"
            sys_version = ""

            def log_message(self, format, *args):
                return

            def _respond(self, status: int, value: dict) -> None:
                body = _json_bytes(value)
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                if self.path != _ROUTE:
                    self._respond(404, {"ok": False, "reason": "NOT_FOUND"})
                    return
                peer_certificate = self.connection.getpeercert(binary_form=True)
                if not peer_certificate:
                    self._respond(403, {"ok": False, "reason": "CLIENT_CERTIFICATE_REQUIRED"})
                    return
                fingerprint = hashlib.sha256(peer_certificate).hexdigest()
                if fingerprint not in outer._allowed_clients:
                    self._respond(403, {"ok": False, "reason": "CLIENT_CERTIFICATE_NOT_ALLOWED"})
                    return
                if self.headers.get_content_type() != "application/json":
                    self._respond(415, {"ok": False, "reason": "JSON_REQUIRED"})
                    return
                # Reject ambiguous HTTP framing. This endpoint accepts only
                # one explicit Content-Length and never accepts chunked bodies.
                content_lengths = self.headers.get_all("Content-Length", [])
                transfer_encodings = self.headers.get_all("Transfer-Encoding", [])
                if transfer_encodings or len(content_lengths) > 1:
                    self._respond(400, {"ok": False, "reason": "AMBIGUOUS_HTTP_FRAMING"})
                    return
                raw_length = content_lengths[0] if content_lengths else None
                if raw_length is None or not raw_length.isascii() or not raw_length.isdigit():
                    self._respond(411, {"ok": False, "reason": "CONTENT_LENGTH_REQUIRED"})
                    return
                if len(raw_length) > 10:
                    self._respond(413, {"ok": False, "reason": "REQUEST_TOO_LARGE"})
                    return
                length = int(raw_length)
                if length < 1 or length > outer._max_request_bytes:
                    self._respond(413, {"ok": False, "reason": "REQUEST_TOO_LARGE"})
                    return
                body = self.rfile.read(length)
                if len(body) != length:
                    self._respond(400, {"ok": False, "reason": "INCOMPLETE_REQUEST"})
                    return
                try:
                    payload = json.loads(
                        body, object_pairs_hook=_unique_object,
                        parse_constant=_reject_constant,
                    )
                    if not isinstance(payload, dict):
                        self._respond(400, {"ok": False, "reason": "JSON_OBJECT_REQUIRED"})
                        return
                except (json.JSONDecodeError, UnicodeDecodeError, ValueError, RecursionError):
                    self._respond(400, {"ok": False, "reason": "INVALID_JSON_REQUEST"})
                    return
                try:
                    result = outer._handler(payload, fingerprint)
                    if not isinstance(result, dict):
                        raise TypeError("handler result must be a JSON object")
                    response = _json_bytes({"ok": True, "result": result})
                    if len(response) > outer._max_response_bytes:
                        self._respond(502, {"ok": False, "reason": "RESPONSE_TOO_LARGE"})
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(response)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(response)
                except PermissionError:
                    self._respond(403, {"ok": False, "reason": "APPLICATION_PEER_NOT_ALLOWED"})
                except Exception:
                    self._respond(500, {"ok": False, "reason": "HANDLER_FAILURE"})

            def do_GET(self):
                self._respond(405, {"ok": False, "reason": "METHOD_NOT_ALLOWED"})

        self._server = Server((host, port), RequestHandler)
        self._closed = False
        self._close_lock = threading.Lock()

    @property
    def address(self) -> tuple[str, int]:
        host, port = self._server.server_address[:2]
        return host, port

    def serve_forever(self, poll_interval: float = 0.25) -> None:
        if self._closed:
            raise RuntimeError("server is closed")
        self._server.serve_forever(poll_interval=poll_interval)

    def shutdown(self) -> None:
        if not self._closed:
            self._server.shutdown()

    def close(self) -> None:
        with self._close_lock:
            if not self._closed:
                self._server.server_close()
                self._closed = True


class MutualTLSJSONClient:
    """One-shot HTTPS JSON client with CA validation and mandatory client cert."""

    def __init__(
        self,
        *,
        server_ca_certificate: str,
        client_certificate: str,
        client_private_key: str,
        timeout_seconds: int = 10,
        max_request_bytes: int = 1_048_576,
        max_response_bytes: int = 1_048_576,
    ) -> None:
        for name, value in (
            ("timeout_seconds", timeout_seconds),
            ("max_request_bytes", max_request_bytes),
            ("max_response_bytes", max_response_bytes),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if max_request_bytes > 16 * 1024 * 1024 or max_response_bytes > 16 * 1024 * 1024:
            raise ValueError("transport message limits may not exceed 16 MiB")
        context = ssl.create_default_context(cafile=server_ca_certificate)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(client_certificate, client_private_key)
        self._context = context
        self._timeout = timeout_seconds
        self._max_request_bytes = max_request_bytes
        self._max_response_bytes = max_response_bytes

    def post_json(self, url: str, payload: dict) -> dict:
        if not isinstance(url, str):
            raise TypeError("url must be text")
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.path != _ROUTE or parsed.query or parsed.fragment):
            raise ValueError("URL must be HTTPS and target the fixed ASI MGX route")
        body = _json_bytes(payload)
        if len(body) < 1 or len(body) > self._max_request_bytes:
            raise ValueError("request exceeds configured transport size limit")
        request = Request(
            url, data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        opener = build_opener(_NoRedirect, HTTPSHandler(context=self._context))
        with opener.open(request, timeout=self._timeout) as response:
            if response.headers.get_content_type() != "application/json":
                raise ValueError("server returned a non-JSON response")
            raw = response.read(self._max_response_bytes + 1)
        if len(raw) > self._max_response_bytes:
            raise ValueError("response exceeds configured transport size limit")
        decoded = json.loads(
            raw, object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
        if not isinstance(decoded, dict) or decoded.get("ok") is not True:
            raise RuntimeError("remote ASI endpoint rejected the request")
        result = decoded.get("result")
        if not isinstance(result, dict):
            raise ValueError("remote ASI response has an invalid shape")
        return result
