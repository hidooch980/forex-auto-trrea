from dataclasses import replace
from http.client import HTTPSConnection
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from mgx.mobile_lan import MobileLANClient, MobileLANServer, PAIR, REPORT, UPDATE
from mgx.mobile_lan_preview import demo_snapshot
from mgx.mobile_pairing import PairingDenied, PairingRegistry


@unittest.skipUnless(shutil.which("openssl"), "TLS integration tests require OpenSSL")
class MobileLANTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.cert, cls.key = Path(temp.name) / "cert.pem", Path(temp.name) / "key.pem"
        subprocess.run(["openssl", "req", "-new", "-x509", "-newkey", "rsa:2048",
                        "-nodes", "-days", "1", "-subj", "/CN=MGX-Test",
                        "-out", str(cls.cert), "-keyout", str(cls.key)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = 1800000000
        self.db = PairingRegistry(Path(temp.name) / "pairing.db", clock=lambda: self.now)
        self.calls = []
        self.wrong_scope = False

        def snapshot(scope):
            self.calls.append(scope.installation_id)
            value = demo_snapshot(scope)
            value["balance"] = 100 if scope.owner_id == "alice" else 200
            value["account_ref"] = "alien" if self.wrong_scope else scope.account_ref
            return value

        for name in ("alice", "bob"):
            self.db.register_installation(owner_id=name, installation_id=name + "-pc",
                                          account_ref=name + "-account")
        # Actual TCP/TLS packets on loopback; replace interface choice only for test portability.
        with patch.object(MobileLANServer, "server_bind",
                          lambda server: server.socket.bind(("127.0.0.1", 0))):
            self.srv = MobileLANServer("192.168.10.2", 9443, certfile=self.cert, keyfile=self.key,
                                       registry=self.db, read_snapshot=snapshot)
        self.addCleanup(self.srv.server_close)
        self.srv.verify_request = lambda *_: True
        self.worker = Thread(target=self.srv.serve_forever, kwargs={"poll_interval": .025}, daemon=True)
        self.worker.start()
        self.addCleanup(self.worker.join, 2)
        self.addCleanup(self.srv.shutdown)
        self.port = self.srv.socket.getsockname()[1]
        real_connect = socket.create_connection
        remap = patch("socket.create_connection", lambda addr, *a, **k:
                      real_connect(("127.0.0.1", self.port), *a, **k))
        remap.start()
        self.addCleanup(remap.stop)

    def invite(self, owner):
        return self.db.issue_invite(owner_id=owner, installation_id=owner + "-pc",
                                   endpoint=self.srv.endpoint, tls_fingerprint_sha256=self.srv.pin)

    def pair(self, owner):
        invite = self.invite(owner)
        client = MobileLANClient(invite)
        status, device = client.call("POST", PAIR, payload={"invite": invite.invite})
        self.assertEqual(status, 201)
        return client, device

    def test_bad_certificate_cannot_spend_invite_then_good_pin_succeeds_once(self):
        invitation = self.invite("alice")
        payload = {"invite": invitation.invite}
        bad = MobileLANClient(replace(invitation, tls_fingerprint_sha256="0" * 64))
        with self.assertRaises(PairingDenied):
            bad.call("POST", PAIR, payload=payload)
        good = MobileLANClient(invitation)
        self.assertEqual(good.call("POST", PAIR, payload=payload)[0], 201)
        self.assertEqual(good.call("POST", PAIR, payload=payload)[0], 403)

    def test_two_owners_bound_data_revocation_and_read_only(self):
        for owner, expected in (("alice", 100), ("bob", 200)):
            client, phone = self.pair(owner)
            bearer = phone["bearer"]
            status, data = client.call("GET", REPORT, bearer=bearer)
            self.assertEqual(status, 200)
            self.assertEqual(data["balance"], expected)
            self.assertFalse(data["execution_allowed"])
            self.assertNotIn("account_ref", data)
            self.db.revoke_device(owner_id=owner, device_id=phone["device_id"])
            self.assertEqual(client.call("GET", REPORT, bearer=bearer)[0], 403)
        self.assertEqual(self.calls, ["alice-pc", "bob-pc"])

    def test_report_cross_account_fails_closed(self):
        client, phone = self.pair("alice")
        self.wrong_scope = True
        self.assertEqual(client.call("GET", REPORT, bearer=phone["bearer"]),
                         (503, {"error": "report_unavailable"}))

    def test_schedule_demo_only_requires_local_opt_in_and_is_idempotent(self):
        client, phone = self.pair("alice")
        token = phone["bearer"]
        self.assertEqual(client.call("POST", UPDATE, bearer=token)[0], 403)
        self.db.set_update_permission(owner_id="alice", device_id=phone["device_id"], allowed=True)
        # A phone cannot supply release URLs, account selectors or a filename.
        self.assertEqual(client.call("POST", UPDATE, bearer=token,
                                     payload={"file": "bad.ex5", "url": "https://example.com"})[0], 400)
        status, ticket = client.call("POST", UPDATE, bearer=token)
        self.assertEqual(status, 202)
        self.assertEqual(ticket["state"], "QUEUED_DEMO")
        self.assertFalse(ticket["execution_allowed"])
        self.assertEqual(client.call("POST", UPDATE, bearer=token), (status, ticket))
        self.now = phone["expires_utc_epoch"]
        fresh_client, fresh = self.pair("alice")
        self.db.set_update_permission(owner_id="alice", device_id=fresh["device_id"], allowed=True)
        status, new = fresh_client.call("POST", UPDATE, bearer=fresh["bearer"])
        self.assertEqual(status, 202)
        self.assertEqual(new["state"], "QUEUED_DEMO")
        self.assertNotEqual(new["request_id"], ticket["request_id"])

    def test_no_query_cookies_browsing_or_local_admin_route(self):
        conn = HTTPSConnection("192.168.10.2", 9443, context=ssl._create_unverified_context())
        self.addCleanup(conn.close)
        for method, path, headers, expected in (
                ("GET", REPORT + "?account=bob", {}, 404),
                ("POST", "/mobile/v1/admin", {}, 404),
                ("GET", REPORT, {"Origin": "https://example.com"}, 400),
                ("GET", REPORT, {"Cookie": "device=abc"}, 400),
                ("GET", REPORT, {"Host": "example.com"}, 400)):
            conn.request(method, path, headers=headers)
            response = conn.getresponse()
            self.assertEqual(response.status, expected)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            response.read()

    def test_listener_refuses_non_private_addresses(self):
        self.assertFalse(MobileLANServer.verify_request(self.srv, None, ("127.0.0.1", 123)))
        self.assertTrue(MobileLANServer.verify_request(self.srv, None, ("192.168.1.25", 123)))
        for host in ("0.0.0.0", "127.0.0.1", "8.8.8.8", "localhost"):
            with self.subTest(host=host), self.assertRaises(PairingDenied):
                MobileLANServer(host, 9443, certfile=self.cert, keyfile=self.key,
                                registry=self.db, read_snapshot=demo_snapshot)


if __name__ == "__main__":
    unittest.main()
