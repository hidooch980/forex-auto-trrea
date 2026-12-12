"""Tests for durable Ed25519 public-key lifecycle and audit controls."""
from datetime import datetime, timezone
import sqlite3
import tempfile
import unittest
from pathlib import Path

from asi_core import (
    Ed25519ProposalAuthenticator,
    Ed25519ProposalSigner,
    SQLiteEd25519KeyRegistry,
)


class SQLiteEd25519KeyRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp.name) / "key-registry.sqlite3")
        self.allowed = True
        self.actions = []
        self.now = lambda: datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)

        def authorize(action, specialist_id, key_id, actor_id):
            self.actions.append((action, specialist_id, key_id, actor_id))
            return self.allowed

        self.registry = SQLiteEd25519KeyRegistry(
            self.database, authorize=authorize, clock=self.now,
        )
        self.signer, self.public = Ed25519ProposalSigner.generate("MGX", "mgx-key-v1")
        self.start = "2026-12-01T00:00:00+00:00"
        self.end = "2027-01-01T00:00:00+00:00"

    def tearDown(self):
        self.registry.close()
        self.temp.cleanup()

    def provision(self):
        return self.registry.provision(
            "MGX", "mgx-key-v1", self.public, self.start, self.end,
            actor_id="security-admin",
        )

    def test_provision_persists_public_key_and_verifier_can_load_it(self):
        self.assertTrue(self.provision())
        loaded = self.registry.load_trusted_keys()
        self.assertEqual(loaded[("MGX", "mgx-key-v1")].public_key_bytes, self.public)
        verifier = Ed25519ProposalAuthenticator(loaded, clock=self.now)
        envelope = self.signer.sign(
            "registry-proposal", "registry-nonce",
            "2026-12-12T10:00:00+00:00", "Read-only proposal", ("ev-1",),
        )
        self.assertTrue(verifier.verify(envelope).accepted)
        self.assertTrue(self.registry.verify_audit_chain())

    def test_revocation_is_durable_and_verifier_rejects_key(self):
        self.assertTrue(self.provision())
        self.assertTrue(self.registry.revoke(
            "MGX", "mgx-key-v1", actor_id="security-admin",
        ))
        loaded = self.registry.load_trusted_keys()
        self.assertTrue(loaded[("MGX", "mgx-key-v1")].revoked)
        verifier = Ed25519ProposalAuthenticator(loaded, clock=self.now)
        envelope = self.signer.sign(
            "registry-revoked", "registry-revoked-nonce",
            "2026-12-12T10:00:00+00:00", "Must reject", ("ev-2",),
        )
        self.assertEqual(verifier.verify(envelope).reason, "KEY_REVOKED")

    def test_unauthorized_admin_operations_fail_closed(self):
        self.allowed = False
        self.assertFalse(self.provision())
        self.assertEqual(self.registry.load_trusted_keys(), {})
        self.assertEqual(self.actions[0][0], "PROVISION")
        self.assertFalse(self.registry.revoke(
            "MGX", "mgx-key-v1", actor_id="security-admin",
        ))

    def test_duplicate_provision_and_second_revocation_are_rejected(self):
        self.assertTrue(self.provision())
        with self.assertRaises(sqlite3.IntegrityError):
            self.provision()
        self.assertTrue(self.registry.revoke(
            "MGX", "mgx-key-v1", actor_id="security-admin",
        ))
        self.assertFalse(self.registry.revoke(
            "MGX", "mgx-key-v1", actor_id="security-admin",
        ))

    def test_invalid_key_window_and_naive_timestamp_are_rejected(self):
        with self.assertRaises(ValueError):
            self.registry.provision(
                "MGX", "bad-window", self.public, self.end, self.start,
                actor_id="security-admin",
            )
        with self.assertRaises(ValueError):
            self.registry.provision(
                "MGX", "naive-time", self.public,
                "2026-12-01T00:00:00", self.end,
                actor_id="security-admin",
            )

    def test_audit_events_are_append_only(self):
        self.assertTrue(self.provision())
        with self.assertRaises(sqlite3.DatabaseError):
            self.registry._connection.execute(
                "DELETE FROM asi_ed25519_key_events"
            )
        with self.assertRaises(sqlite3.DatabaseError):
            self.registry._connection.execute(
                "UPDATE asi_ed25519_key_events SET actor_id='tampered'"
            )
        self.assertTrue(self.registry.verify_audit_chain())

    def test_hash_chain_detects_tampering_if_database_triggers_are_bypassed(self):
        self.assertTrue(self.provision())
        self.registry._connection.execute("DROP TRIGGER asi_ed25519_events_no_update")
        self.registry._connection.execute(
            "UPDATE asi_ed25519_key_events SET actor_id='tampered' WHERE sequence=1"
        )
        self.assertFalse(self.registry.verify_audit_chain())
        with self.assertRaises(RuntimeError):
            self.registry.load_trusted_keys()


    def test_key_projection_tampering_is_detected_even_when_event_chain_is_intact(self):
        self.assertTrue(self.provision())
        self.registry._connection.execute(
            "UPDATE asi_ed25519_keys SET public_key=? WHERE specialist_id='MGX'",
            (b"z" * 32,),
        )
        self.assertFalse(self.registry.verify_audit_chain())
        with self.assertRaises(RuntimeError):
            self.registry.load_trusted_keys()


    def test_provision_and_revocation_survive_process_restart(self):
        self.assertTrue(self.provision())
        self.assertTrue(self.registry.revoke(
            "MGX", "mgx-key-v1", actor_id="security-admin",
        ))
        self.registry.close()

        reopened = SQLiteEd25519KeyRegistry(
            self.database, authorize=lambda *_: True, clock=self.now,
        )
        self.registry = reopened
        self.assertTrue(reopened.verify_audit_chain())
        loaded = reopened.load_trusted_keys()
        self.assertTrue(loaded[("MGX", "mgx-key-v1")].revoked)

    def test_live_registry_revocation_takes_effect_without_rebuilding_verifier(self):
        self.assertTrue(self.provision())
        verifier = Ed25519ProposalAuthenticator(
            key_registry=self.registry, clock=self.now,
        )
        accepted = self.signer.sign(
            "before-revoke", "before-revoke-nonce",
            "2026-12-12T10:00:00+00:00", "Before revocation", ("ev-before",),
        )
        self.assertTrue(verifier.verify(accepted).accepted)

        self.assertTrue(self.registry.revoke(
            "MGX", "mgx-key-v1", actor_id="security-admin",
        ))
        rejected = self.signer.sign(
            "after-revoke", "after-revoke-nonce",
            "2026-12-12T10:00:00+00:00", "After revocation", ("ev-after",),
        )
        self.assertEqual(verifier.verify(rejected).reason, "KEY_REVOKED")

    def test_live_registry_integrity_failure_fails_closed(self):
        self.assertTrue(self.provision())
        verifier = Ed25519ProposalAuthenticator(
            key_registry=self.registry, clock=self.now,
        )
        self.registry._connection.execute(
            "UPDATE asi_ed25519_keys SET public_key=? WHERE specialist_id='MGX'",
            (b"q" * 32,),
        )
        envelope = self.signer.sign(
            "registry-corrupt", "registry-corrupt-nonce",
            "2026-12-12T10:00:00+00:00", "Must fail closed", ("ev-corrupt",),
        )
        self.assertEqual(verifier.verify(envelope).reason, "KEY_REGISTRY_UNAVAILABLE")

    def test_concurrent_verification_and_revocation_remain_fail_closed_after_revoke(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        self.assertTrue(self.provision())
        verifier = Ed25519ProposalAuthenticator(
            key_registry=self.registry, clock=self.now,
        )
        workers = 12
        barrier = Barrier(workers + 1)
        envelopes = [
            self.signer.sign(
                f"race-proposal-{index}", f"race-nonce-{index}",
                "2026-12-12T10:00:00+00:00",
                "Concurrent read-only proposal", (f"race-ev-{index}",),
            )
            for index in range(workers)
        ]

        def verify_one(envelope):
            barrier.wait()
            result = verifier.verify(envelope)
            self.assertFalse(result.execution_authorized)
            return result.reason

        def revoke_one():
            barrier.wait()
            return self.registry.revoke(
                "MGX", "mgx-key-v1", actor_id="security-admin",
            )

        with ThreadPoolExecutor(max_workers=workers + 1) as pool:
            futures = [pool.submit(verify_one, envelope) for envelope in envelopes]
            revoke_future = pool.submit(revoke_one)
            reasons = [future.result(timeout=15) for future in futures]
            self.assertTrue(revoke_future.result(timeout=15))

        self.assertTrue(all(
            reason in {"AUTHENTICATED_ED25519", "KEY_REVOKED"}
            for reason in reasons
        ))
        after = self.signer.sign(
            "after-race-revoke", "after-race-revoke-nonce",
            "2026-12-12T10:00:00+00:00",
            "Must be rejected after revocation completes", ("after-race-ev",),
        )
        self.assertEqual(verifier.verify(after).reason, "KEY_REVOKED")
        self.assertFalse(self.registry.verify_audit_chain() is False)

    def test_registry_and_static_mapping_are_mutually_exclusive(self):
        self.assertTrue(self.provision())
        with self.assertRaises(ValueError):
            Ed25519ProposalAuthenticator(
                self.registry.load_trusted_keys(),
                key_registry=self.registry,
                clock=self.now,
            )

    def test_authorization_callback_exception_fails_closed(self):
        self.registry.close()
        self.registry = SQLiteEd25519KeyRegistry(
            self.database,
            authorize=lambda *_: (_ for _ in ()).throw(RuntimeError("auth unavailable")),
            clock=self.now,
        )
        self.assertFalse(self.provision())
        self.assertEqual(self.registry.load_trusted_keys(), {})


if __name__ == "__main__":
    unittest.main()
