"""Opt-in, private IPv4 HTTPS transport for an MGX pairing registry."""
from __future__ import annotations

import hashlib
import hmac
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import ssl
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from mgx.mobile_account_view import load_private_report
from mgx.mobile_pairing import InviteLink, PairingDenied, _endpoint

PAIR = "/mobile/v1/pair"
REPORT = "/mobile/v1/account"
UPDATE = "/mobile/v1/demo-update"
_MAX_BODY = 128
_MAX_REPLY = 65_536
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def certificate_pin(certfile):
    """Fingerprint of the leaf DER certificate, as stored in the invitation."""
    pem = Path(certfile).read_text(encoding="ascii")
    leaf = pem.split("-----END CERTIFICATE-----", 1)[0] + "-----END CERTIFICATE-----"
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(leaf)).hexdigest()


class MobileLANServer(ThreadingHTTPServer):
    """Preview, not a public HTTP server. No local administration over HTTP."""
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, host, port, *, certfile, keyfile, registry, read_snapshot):
        # Validate before opening a socket. No wildcard, loopback, DNS or public listener.
        self.endpoint = _endpoint(f"https://{host}:{port}")
        self.pin = certificate_pin(certfile)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.minimum_version = ssl.TLSVersion.TLSv1_2
        self.tls.load_cert_chain(certfile, keyfile)
        self.registry = registry
        self.read_snapshot = read_snapshot
        self._slots = BoundedSemaphore(12)
        super().__init__((host, port), _Handler)

    def verify_request(self, request, client_address):
        try:
            _endpoint(f"https://{client_address[0]}:443")
        except PairingDenied:
            return False
        return True

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        conn = request
        try:
            request.settimeout(3)
            conn = self.tls.wrap_socket(request, server_side=True)
            self.finish_request(conn, client_address)
        except OSError:
            pass
        except Exception:
            # No request or credential bytes in service logs.
            self.handle_error(conn, client_address)
        finally:
            self.shutdown_request(conn)
            self._slots.release()

    def handle_error(self, request, client_address):
        # The public protocol returns a generic failure; don't log request context.
        pass


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _reply(self, status, data):
        body = json.dumps(data, separators=(",", ":"), allow_nan=False).encode("ascii")
        if len(body) > _MAX_REPLY:
            status, body = 503, b'{"error":"unavailable"}'
        self.close_connection = True
        self.send_response_only(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        self._reply(code, {"error": "invalid_request"})

    def handle_expect_100(self):
        self._reply(417, {"error": "invalid_request"})
        return False

    def _valid_envelope(self):
        host = urlsplit(self.server.endpoint).netloc
        return (self.headers.get_all("Host") == [host] and not any(
            key in self.headers for key in ("Transfer-Encoding", "Content-Encoding",
                                           "Expect", "Origin", "Cookie")))

    def _length(self):
        values = self.headers.get_all("Content-Length", [])
        if not values:
            return 0
        if len(values) != 1 or not re.fullmatch(r"[0-9]{1,3}", values[0]):
            return -1
        return int(values[0])

    def _bearer(self):
        values = self.headers.get_all("Authorization", [])
        if len(values) != 1 or not values[0].startswith("Bearer "):
            raise PairingDenied("Not authorized.")
        value = values[0][7:]
        if not _TOKEN.fullmatch(value):
            raise PairingDenied("Not authorized.")
        return value

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def _dispatch(self):
        if not self._valid_envelope():
            return self._reply(400, {"error": "invalid_request"})
        length = self._length()
        key = self.command, self.path
        try:
            if key == ("POST", PAIR):
                if (not 0 < length <= _MAX_BODY or "Authorization" in self.headers
                        or self.headers.get_all("Content-Type") != ["application/json"]):
                    return self._reply(400, {"error": "invalid_request"})
                raw = self.rfile.read(length)
                # Exactly one field, no duplicates, selectors or alternate encodings.
                match = re.fullmatch(rb'\s*\{\s*"invite"\s*:\s*"([A-Za-z0-9_-]{43})"\s*\}\s*', raw)
                if len(raw) != length or not match:
                    return self._reply(400, {"error": "invalid_request"})
                grant = self.server.registry.redeem_invite(match[1].decode("ascii"))
                status, result = 201, {"device_id": grant.device_id, "bearer": grant.bearer,
                                       "expires_utc_epoch": grant.expires_utc_epoch}
            elif key in (("GET", REPORT), ("POST", UPDATE)):
                if length != 0:
                    return self._reply(400, {"error": "invalid_request"})
                bearer = self._bearer()
                if key == ("GET", REPORT):
                    # Separate token rejection from an unavailable bound data source.
                    self.server.registry.scope_for_device(bearer)
                    try:
                        result = load_private_report(self.server.registry, bearer,
                                                     self.server.read_snapshot)
                    except PairingDenied:
                        return self._reply(503, {"error": "report_unavailable"})
                    status = 200
                else:
                    status, result = 202, self.server.registry.request_demo_update(bearer)
            else:
                return self._reply(404, {"error": "not_found"})
        except PairingDenied:
            return self._reply(403, {"error": "not_authorized"})
        except Exception:
            return self._reply(503, {"error": "unavailable"})
        self._reply(status, result)


class MobileLANClient:
    """Reference client for desktop integration tests; not an Android client."""

    def __init__(self, invitation: InviteLink):
        invitation.to_qr_payload()
        self.invitation = invitation

    def call(self, method, path, *, bearer=None, payload=None):
        if (method, path) not in (("POST", PAIR), ("GET", REPORT), ("POST", UPDATE)):
            raise ValueError("Unsupported mobile operation.")
        endpoint = urlsplit(self.invitation.endpoint)
        # Trust is established only by the out-of-band exact leaf pin below.
        # This connection is never used for ordinary web destinations.
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.check_hostname = False
        tls.verify_mode = ssl.CERT_NONE
        headers = {"Connection": "close"}
        if bearer is not None:
            if not isinstance(bearer, str) or not _TOKEN.fullmatch(bearer):
                raise PairingDenied("Invalid bearer.")
            headers["Authorization"] = "Bearer " + bearer
        body = None if payload is None else json.dumps(payload, separators=(",", ":"))
        if body is not None:
            headers["Content-Type"] = "application/json"
        conn = HTTPSConnection(endpoint.hostname, endpoint.port, context=tls, timeout=4)
        conn.auto_open = False  # Never let request() open a second, unchecked socket.
        try:
            conn.connect()
            der = conn.sock.getpeercert(binary_form=True)
            if not der or not hmac.compare_digest(hashlib.sha256(der).hexdigest(),
                                                   self.invitation.tls_fingerprint_sha256):
                raise PairingDenied("Desktop certificate did not match the invitation.")
            # No HTTP request, including the invite or bearer, is sent before the pin check.
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            raw = response.read(_MAX_REPLY + 1)
            if len(raw) > _MAX_REPLY or response.getheader("Content-Type") != "application/json":
                raise PairingDenied("Invalid desktop response.")
            return response.status, json.loads(raw)
        finally:
            conn.close()
