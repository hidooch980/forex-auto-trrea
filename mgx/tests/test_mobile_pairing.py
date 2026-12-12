from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mgx.mobile_account_view import load_private_report
from mgx.mobile_pairing import (
    AccountScope, InviteLink, PairingDenied, PairingRegistry, SCOPES,
)


class MobilePairingTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "pairing.sqlite"
        self.now = 1800000000
        self.db = PairingRegistry(self.path, clock=lambda: self.now)
        for key in ("alice", "bob"):
            self.db.register_installation(owner_id=key, installation_id=key + "-pc",
                                          account_ref=key + "-acct")

    def invite(self, owner="alice"):
        return self.db.issue_invite(owner_id=owner, installation_id=owner + "-pc",
                                    endpoint="https://192.168.10.2:8443",
                                    tls_fingerprint_sha256="a" * 64)

    def test_qr_roundtrip_and_private_https_only(self):
        code = self.invite()
        self.assertEqual(InviteLink.from_qr_payload(code.to_qr_payload()), code)
        for wrong in ("http://192.168.1.40:8443", "https://1.2.3.4:443",
                      "https://user@192.168.1.1:443", "https://192.168.1.1:443/other",
                      "https://127.0.0.1:443", "https://192.168.1.2:0"):
            with self.subTest(wrong=wrong), self.assertRaises(PairingDenied):
                InviteLink(wrong, "b" * 64, code.invite, self.now + 120).to_qr_payload()

    def test_one_invite_only_one_phone_even_in_concurrent_requests(self):
        invite = self.invite().invite

        def attempt(_):
            try:
                return self.db.redeem_invite(invite)
            except PairingDenied:
                return None

        with ThreadPoolExecutor(max_workers=8) as executor:
            grants = [g for g in executor.map(attempt, range(16)) if g]
        self.assertEqual(len(grants), 1)
        self.assertEqual(self.db.scope_for_device(grants[0].bearer),
                         AccountScope("alice-pc", "alice", "alice-acct", SCOPES))
        self.assertNotIn(invite.encode(), self.path.read_bytes())
        self.assertNotIn(grants[0].bearer.encode(), self.path.read_bytes())

    def test_expiry_owner_revoke_and_no_account_rebinding(self):
        expired = self.invite()
        self.now += 120
        with self.assertRaises(PairingDenied):
            self.db.redeem_invite(expired.invite)
        grant = self.db.redeem_invite(self.invite().invite)
        with self.assertRaises(PairingDenied):
            self.db.register_installation(owner_id="bob", installation_id="alice-pc",
                                          account_ref="bob-acct")
        with self.assertRaises(PairingDenied):
            self.db.revoke_device(owner_id="bob", device_id=grant.device_id)
        self.db.revoke_device(owner_id="alice", device_id=grant.device_id)
        with self.assertRaises(PairingDenied):
            self.db.scope_for_device(grant.bearer)

    def test_separate_accounts_and_no_leak_on_wrong_provider_data(self):
        alice = self.db.redeem_invite(self.invite("alice").invite)
        bob = self.db.redeem_invite(self.invite("bob").invite)

        def sample(scope):
            customer = scope.owner_id
            return dict(installation_id=scope.installation_id, owner_id=customer,
                        account_ref=scope.account_ref, as_of_utc="2027-01-15T08:00:00Z",
                        source="SYNTHETIC_FIXTURE", currency="USD",
                        balance=1000 if customer == "alice" else 2000, equity=1100,
                        used_margin=100, free_margin=1000, risk_used=1.5,
                        open_positions=[dict(symbol="EURUSD", side="BUY", volume=0.1,
                                             unrealized_pnl=2, internal_ticket="secret")],
                        recent_closed=[], broker_password="never publish")

        clock = datetime(2027, 1, 15, 8, 0, 10, tzinfo=timezone.utc)
        one = load_private_report(self.db, alice.bearer, sample, now=clock)
        two = load_private_report(self.db, bob.bearer, sample, now=clock)
        self.assertEqual((one["balance"], two["balance"]), (1000, 2000))
        self.assertEqual(one["freshness"], "FRESH")
        self.assertFalse(one["execution_allowed"])
        self.assertNotIn("broker_password", one)
        self.assertNotIn("internal_ticket", one["open_positions"][0])
        with self.assertRaises(PairingDenied):
            load_private_report(self.db, alice.bearer,
                                lambda _: sample(self.db.scope_for_device(bob.bearer)), now=clock)
        stale = datetime(2027, 1, 15, 8, 3, 10, tzinfo=timezone.utc)
        self.assertEqual(load_private_report(self.db, alice.bearer, sample, now=stale)["freshness"],
                         "STALE")

    def test_update_is_optional_owner_scoped_demonstration_request_only(self):
        alice = self.db.redeem_invite(self.invite("alice").invite)
        bob = self.db.redeem_invite(self.invite("bob").invite)
        with self.assertRaises(PairingDenied):
            self.db.request_demo_update(alice.bearer)
        with self.assertRaises(PairingDenied):
            self.db.set_update_permission(owner_id="bob", device_id=alice.device_id, allowed=True)
        self.db.set_update_permission(owner_id="alice", device_id=alice.device_id, allowed=True)
        first = self.db.request_demo_update(alice.bearer)
        self.assertEqual(first, self.db.request_demo_update(alice.bearer))
        self.assertEqual(first["state"], "QUEUED_DEMO")
        self.assertFalse(first["execution_allowed"])
        with self.assertRaises(PairingDenied):
            self.db.request_demo_update(bob.bearer)
        self.db.set_update_permission(owner_id="bob", device_id=bob.device_id, allowed=True)
        other = self.db.request_demo_update(bob.bearer)
        self.assertNotEqual(first["request_id"], other["request_id"])
        self.db.set_update_permission(owner_id="alice", device_id=alice.device_id, allowed=False)
        with self.assertRaises(PairingDenied):
            self.db.request_demo_update(alice.bearer)
        self.assertEqual(self.db.request_demo_update(bob.bearer), other)
