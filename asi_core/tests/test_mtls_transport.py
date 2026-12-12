import hashlib
import ipaddress
import socket
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

from asi_core.mtls_transport import MutualTLSJSONClient, MutualTLSJSONServer


def write_identity(directory: Path, name: str, ca_key, ca_cert, *, server=False):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.utcnow()
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=2))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
    )
    if server:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName("localhost"),
                x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
            ]), critical=False,
        ).add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False,
        )
    else:
        builder = builder.add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False,
        )
    cert = builder.sign(ca_key, hashes.SHA256())
    cert_path = directory / f"{name}.crt.pem"
    key_path = directory / f"{name}.key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    return cert, cert_path, key_path


class MutualTLSJSONTransportTests(unittest.TestCase):
    def make_ca(self, directory: Path):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ASI test CA")])
        now = datetime.utcnow()
        cert = (
            x509.CertificateBuilder()
            .subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=2))
            .not_valid_after(now + timedelta(days=2))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256())
        )
        path = directory / "ca.pem"
        path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        return key, cert, path

    def start_server(self, server):
        ready = threading.Event()
        def run():
            ready.set()
            server.serve_forever()
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.assertTrue(ready.wait(2))
        time.sleep(0.05)
        return thread

    def test_mutual_tls_request_requires_pinned_client_and_returns_json(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            ca_key, ca_cert, ca_path = self.make_ca(directory)
            server_cert, server_cert_path, server_key_path = write_identity(
                directory, "localhost", ca_key, ca_cert, server=True,
            )
            client_cert, client_cert_path, client_key_path = write_identity(
                directory, "mgx-client", ca_key, ca_cert,
            )
            fingerprint = hashlib.sha256(
                client_cert.public_bytes(serialization.Encoding.DER)
            ).hexdigest()
            server = MutualTLSJSONServer(
                "127.0.0.1", 0,
                server_certificate=str(server_cert_path),
                server_private_key=str(server_key_path),
                client_ca_certificate=str(ca_path),
                allowed_client_sha256=frozenset({fingerprint}),
                handler=lambda payload, peer: {
                    "echo": payload["packet_id"], "peer": peer,
                },
            )
            thread = self.start_server(server)
            try:
                host, port = server.address
                client = MutualTLSJSONClient(
                    server_ca_certificate=str(ca_path),
                    client_certificate=str(client_cert_path),
                    client_private_key=str(client_key_path),
                )
                result = client.post_json(
                    f"https://localhost:{port}/v1/mgx/analysis",
                    {"packet_id": "packet-test"},
                )
                self.assertEqual(result["echo"], "packet-test")
                self.assertEqual(result["peer"], fingerprint)
            finally:
                server.shutdown()
                server.close()
                thread.join(timeout=2)

    def test_incomplete_tls_handshake_does_not_block_other_clients(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            ca_key, ca_cert, ca_path = self.make_ca(directory)
            _, server_cert_path, server_key_path = write_identity(
                directory, "localhost", ca_key, ca_cert, server=True,
            )
            client_cert, client_cert_path, client_key_path = write_identity(
                directory, "mgx-client", ca_key, ca_cert,
            )
            fingerprint = hashlib.sha256(
                client_cert.public_bytes(serialization.Encoding.DER)
            ).hexdigest()
            server = MutualTLSJSONServer(
                "127.0.0.1", 0,
                server_certificate=str(server_cert_path),
                server_private_key=str(server_key_path),
                client_ca_certificate=str(ca_path),
                allowed_client_sha256=frozenset({fingerprint}),
                handler=lambda payload, peer: {"echo": payload["packet_id"]},
                socket_timeout_seconds=3,
            )
            thread = self.start_server(server)
            slow_peer = None
            try:
                _, port = server.address
                # Complete TCP connect but deliberately never start TLS.
                slow_peer = socket.create_connection(("127.0.0.1", port), timeout=1)
                client = MutualTLSJSONClient(
                    server_ca_certificate=str(ca_path),
                    client_certificate=str(client_cert_path),
                    client_private_key=str(client_key_path),
                    timeout_seconds=2,
                )
                result = client.post_json(
                    f"https://localhost:{port}/v1/mgx/analysis",
                    {"packet_id": "fast-client"},
                )
                self.assertEqual(result["echo"], "fast-client")
            finally:
                if slow_peer is not None:
                    slow_peer.close()
                server.shutdown()
                server.close()
                thread.join(timeout=2)

    def test_client_certificate_pin_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            ca_key, ca_cert, ca_path = self.make_ca(directory)
            _, server_cert_path, server_key_path = write_identity(
                directory, "localhost", ca_key, ca_cert, server=True,
            )
            _, client_cert_path, client_key_path = write_identity(
                directory, "other-client", ca_key, ca_cert,
            )
            server = MutualTLSJSONServer(
                "127.0.0.1", 0,
                server_certificate=str(server_cert_path),
                server_private_key=str(server_key_path),
                client_ca_certificate=str(ca_path),
                allowed_client_sha256=frozenset({"0" * 64}),
                handler=lambda payload, peer: {"ok": True},
            )
            thread = self.start_server(server)
            try:
                _, port = server.address
                client = MutualTLSJSONClient(
                    server_ca_certificate=str(ca_path),
                    client_certificate=str(client_cert_path),
                    client_private_key=str(client_key_path),
                )
                with self.assertRaises(Exception):
                    client.post_json(
                        f"https://localhost:{port}/v1/mgx/analysis",
                        {"packet_id": "not-allowed"},
                    )
            finally:
                server.shutdown()
                server.close()
                thread.join(timeout=2)

    def test_client_rejects_non_https_and_wrong_route(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            ca_key, ca_cert, ca_path = self.make_ca(directory)
            _, cert_path, key_path = write_identity(directory, "client", ca_key, ca_cert)
            client = MutualTLSJSONClient(
                server_ca_certificate=str(ca_path),
                client_certificate=str(cert_path),
                client_private_key=str(key_path),
            )
            with self.assertRaises(ValueError):
                client.post_json("http://localhost/v1/mgx/analysis", {})
            with self.assertRaises(ValueError):
                client.post_json("https://localhost/other", {})


if __name__ == "__main__":
    unittest.main()
