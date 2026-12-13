import os
import stat
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mgx.contracts.gateway_challenge_store import (
    CAPABILITY,
    GatewayChallengeError,
    PersistentGatewayChallengeStore,
    compute_gateway_handshake_mac,
)

KEY = bytes(range(32))


class GatewayChallengeStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "gateway-challenges.sqlite3"
        self.store = PersistentGatewayChallengeStore(self.path)
        self.binding = {
            "session_id": "session-0001",
            "device_id": "device-0001",
            "identity_epoch": "epoch-01",
            "key_id": "transport-key-01",
            "terminal_instance_id": "terminal-0001",
            "owner_sid": "S-1-5-21-1001",
            "process_image_identity": "sha256:" + "a" * 64,
        }

    def tearDown(self):
        self.temp.cleanup()

    def issue(self, **overrides):
        values = {**self.binding, **overrides}
        return self.store.issue_challenge(**values, now_wall=1000, now_monotonic_ns=10_000)

    def transcript(self, challenge, client_nonce="b" * 64):
        return {
            "protocol_version": "1",
            "session_id": challenge["session_id"],
            "challenge_id": challenge["challenge_id"],
            "device_id": self.binding["device_id"],
            "key_id": self.binding["key_id"],
            "identity_epoch": self.binding["identity_epoch"],
            "server_nonce": challenge["server_nonce"],
            "client_nonce": client_nonce,
            "owner_sid": self.binding["owner_sid"],
            "process_image_identity": self.binding["process_image_identity"],
            "terminal_instance_id": self.binding["terminal_instance_id"],
            "capability": CAPABILITY,
        }

    def consume(self, challenge, *, client_nonce="b" * 64, proof=None, **overrides):
        fields = self.transcript(challenge, client_nonce)
        mac = proof or compute_gateway_handshake_mac(KEY, fields)
        args = {
            "challenge_id": challenge["challenge_id"],
            "server_nonce": challenge["server_nonce"],
            "client_nonce": client_nonce,
            "proof": mac,
            "key_resolver": lambda key_id, device_id, epoch: KEY,
            **self.binding,
        }
        args.update(overrides)
        return self.store.consume_challenge(
            **args, now_wall=1001, now_monotonic_ns=11_000
        )

    def test_database_file_is_owner_only_on_posix(self):
        if os.name != "posix":
            self.skipTest("POSIX mode bits are not portable to Windows ACLs")
        mode = stat.S_IMODE(self.path.stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_database_symlink_path_is_rejected(self):
        link = Path(self.temp.name) / "challenge-link.sqlite3"
        target = Path(self.temp.name) / "unrelated.sqlite3"
        target.write_bytes(b"not a database")
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        with self.assertRaisesRegex(GatewayChallengeError, "database_path_not_regular"):
            PersistentGatewayChallengeStore(link)

    def test_issue_and_consume_read_only_handshake(self):
        challenge = self.issue()
        result = self.consume(challenge)
        self.assertEqual(result["handshake_status"], "ACCEPTED")
        self.assertEqual(result["capability"], CAPABILITY)
        self.assertEqual(result["authorization_status"], "NOT_AUTHORIZED")
        self.assertFalse(result["execution_allowed"])
        self.assertEqual(self.store.status(challenge["challenge_id"]), "CONSUMED")

    def test_only_one_issued_challenge_per_session(self):
        self.issue()
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_active_for_session"):
            self.issue()

    def test_expired_session_challenge_can_be_replaced(self):
        self.store.issue_challenge(
            **self.binding, ttl_seconds=1, now_wall=1000,
            now_monotonic_ns=10_000,
        )
        replacement = self.store.issue_challenge(
            **self.binding, ttl_seconds=1, now_wall=1001,
            now_monotonic_ns=1_000_010_000,
        )
        self.assertEqual(self.store.status(replacement["challenge_id"]), "ISSUED")

    def test_consumed_challenge_cannot_be_replayed(self):
        challenge = self.issue()
        self.consume(challenge)
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_not_issuable"):
            self.consume(challenge)

    def test_key_id_mismatch_rejects_challenge_binding(self):
        challenge = self.issue()
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_peer_binding_mismatch"):
            self.consume(challenge, key_id="unpaired-key")
        self.assertEqual(self.store.status(challenge["challenge_id"]), "REJECTED")

    def test_bad_proof_consumes_challenge_and_fails_closed(self):
        challenge = self.issue()
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_proof_mismatch"):
            self.consume(challenge, proof="f" * 64)
        self.assertEqual(self.store.status(challenge["challenge_id"]), "REJECTED")
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_not_issuable"):
            self.consume(challenge)

    def test_nonce_and_peer_binding_mismatch_rejects_and_consumes(self):
        challenge = self.issue()
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_peer_binding_mismatch"):
            self.consume(challenge, owner_sid="S-1-5-21-attacker")
        self.assertEqual(self.store.status(challenge["challenge_id"]), "REJECTED")

        challenge2 = self.issue(session_id="session-0002")
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_nonce_mismatch"):
            self.store.consume_challenge(
                challenge_id=challenge2["challenge_id"],
                server_nonce="c" * 64, client_nonce="b" * 64,
                proof="d" * 64, key_resolver=lambda *_: KEY,
                **{k: v for k, v in self.binding.items() if k != "session_id"},
                session_id=challenge2["session_id"],
                now_wall=1001, now_monotonic_ns=11_000,
            )
        self.assertEqual(self.store.status(challenge2["challenge_id"]), "REJECTED")

    def test_expired_challenge_is_marked_expired(self):
        challenge = self.store.issue_challenge(
            **self.binding, ttl_seconds=1, now_wall=1000,
            now_monotonic_ns=10_000,
        )
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_expired"):
            self.store.consume_challenge(
                challenge_id=challenge["challenge_id"],
                server_nonce=challenge["server_nonce"], client_nonce="b" * 64,
                proof="c" * 64, key_resolver=lambda *_: KEY,
                **self.binding, now_wall=1001, now_monotonic_ns=1_000_010_000,
            )
        self.assertEqual(self.store.status(challenge["challenge_id"]), "EXPIRED")

    def test_constructing_another_store_handle_does_not_invalidate_live_challenge(self):
        challenge = self.issue()
        second_handle = PersistentGatewayChallengeStore(self.path)
        self.assertEqual(second_handle.status(challenge["challenge_id"]), "ISSUED")
        self.assertEqual(self.consume(challenge)["handshake_status"], "ACCEPTED")

    def test_gateway_restart_invalidates_outstanding_challenges(self):
        challenge = self.issue()
        reopened = PersistentGatewayChallengeStore(self.path)
        self.assertEqual(
            reopened.invalidate_pending_challenges_on_startup(now_wall=1001), 1
        )
        self.assertEqual(reopened.status(challenge["challenge_id"]), "INVALIDATED")
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_not_issuable"):
            reopened.consume_challenge(
                challenge_id=challenge["challenge_id"],
                server_nonce=challenge["server_nonce"], client_nonce="b" * 64,
                proof="c" * 64, key_resolver=lambda *_: KEY,
                **self.binding, now_wall=1001, now_monotonic_ns=11_000,
            )

    def test_concurrent_consumption_has_exactly_one_winner(self):
        challenge = self.issue()

        def attempt(_):
            try:
                self.consume(challenge)
                return "ACCEPTED"
            except GatewayChallengeError:
                return "REJECTED"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(attempt, range(2)))
        self.assertEqual(outcomes.count("ACCEPTED"), 1)
        self.assertEqual(outcomes.count("REJECTED"), 1)
        self.assertEqual(self.store.status(challenge["challenge_id"]), "CONSUMED")

    def test_key_resolution_failure_rejects_and_consumes(self):
        challenge = self.issue()
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_key_or_verifier_unavailable"):
            self.store.consume_challenge(
                challenge_id=challenge["challenge_id"],
                server_nonce=challenge["server_nonce"], client_nonce="b" * 64,
                proof="c" * 64, key_resolver=lambda *_: None,
                **self.binding, now_wall=1001, now_monotonic_ns=11_000,
            )
        self.assertEqual(self.store.status(challenge["challenge_id"]), "REJECTED")

    def test_ttl_and_nonce_validation(self):
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_ttl_invalid"):
            self.store.issue_challenge(**self.binding, ttl_seconds=61)
        challenge = self.issue()
        with self.assertRaisesRegex(GatewayChallengeError, "challenge_nonce_invalid"):
            self.store.consume_challenge(
                challenge_id=challenge["challenge_id"],
                server_nonce="not-a-nonce", client_nonce="b" * 64,
                proof="c" * 64, key_resolver=lambda *_: KEY,
                **self.binding, now_wall=1001, now_monotonic_ns=11_000,
            )

    def test_canonical_transcript_rejects_missing_or_extra_fields(self):
        fields = self.transcript({
            "session_id": "session-0001", "challenge_id": "challenge-0001",
            "server_nonce": "a" * 64,
        })
        with self.assertRaisesRegex(GatewayChallengeError, "transcript_fields_invalid"):
            compute_gateway_handshake_mac(KEY, {**fields, "unexpected": "field"})
        missing = dict(fields)
        missing.pop("device_id")
        with self.assertRaisesRegex(GatewayChallengeError, "transcript_fields_invalid"):
            compute_gateway_handshake_mac(KEY, missing)
        with self.assertRaisesRegex(GatewayChallengeError, "handshake_key_invalid"):
            compute_gateway_handshake_mac(b"short", fields)
        changed_device = {**fields, "device_id": "another-device"}
        self.assertNotEqual(
            compute_gateway_handshake_mac(KEY, fields),
            compute_gateway_handshake_mac(KEY, changed_device),
        )
        invalid_unicode = {**fields, "owner_sid": "\ud800"}
        with self.assertRaisesRegex(GatewayChallengeError, "transcript_value_invalid"):
            compute_gateway_handshake_mac(KEY, invalid_unicode)


if __name__ == "__main__":
    unittest.main()
