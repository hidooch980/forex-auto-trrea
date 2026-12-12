import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from asi_core import Ed25519ProposalAuthenticator, Ed25519ProposalSigner, SQLiteNonceStore
from asi_core.human_approval import (
    HumanApprovalGate, HumanApprovalRequest, approval_manifest,
)


class HumanApprovalGateTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        self.signer, public = Ed25519ProposalSigner.generate("human.admin", "admin-key-v1")
        self.public_key = public
        self.temporary = tempfile.TemporaryDirectory()
        self.nonce_store = SQLiteNonceStore(str(Path(self.temporary.name) / "approval-nonces.db"))
        self.authenticator = Ed25519ProposalAuthenticator(
            {("human.admin", "admin-key-v1"): public},
            nonce_store=self.nonce_store,
            clock=lambda: self.now,
        )
        self.gate = HumanApprovalGate(
            self.authenticator,
            approver_roles={"human.admin": frozenset({"security-admin", "release-manager"})},
            clock=lambda: self.now,
            max_ttl_seconds=900,
        )
        self.request = HumanApprovalRequest(
            "approval-001", "POLICY_CHANGE", "asi-core/policy",
            "a" * 64, "security-admin",
            "2026-12-12T07:59:00+00:00", "2026-12-12T08:05:00+00:00",
        )

    def tearDown(self):
        self.nonce_store.close()
        self.temporary.cleanup()

    def sign(self, request, nonce="approval-nonce-1"):
        return self.signer.sign(
            request.request_id, nonce, "2026-12-12T07:59:30+00:00",
            approval_manifest(request), ("action-sha256:" + request.payload_sha256,),
        )

    def test_exact_role_and_payload_bound_approval_is_verified_but_not_executed(self):
        decision = self.gate.verify(self.request, self.sign(self.request))
        self.assertTrue(decision.accepted)
        self.assertEqual(decision.reason, "HUMAN_APPROVAL_SIGNATURE_VERIFIED")
        self.assertEqual(decision.action_digest, self.request.payload_sha256)
        self.assertFalse(decision.execution_authorized)

    def test_approval_is_single_use(self):
        envelope = self.sign(self.request)
        self.assertTrue(self.gate.verify(self.request, envelope).accepted)
        replay = self.gate.verify(self.request, envelope)
        self.assertFalse(replay.accepted)
        self.assertEqual(replay.reason, "SIGNATURE_REPLAY_DETECTED")

    def test_wrong_payload_or_role_is_rejected(self):
        envelope = self.sign(self.request)
        changed = HumanApprovalRequest(
            self.request.request_id, self.request.action_type, self.request.target,
            "b" * 64, self.request.required_role,
            self.request.created_at, self.request.expires_at,
        )
        self.assertEqual(self.gate.verify(changed, envelope).reason,
                         "APPROVAL_NOT_BOUND_TO_REQUEST")
        wrong_role = HumanApprovalRequest(
            self.request.request_id, self.request.action_type, self.request.target,
            self.request.payload_sha256, "finance-admin",
            self.request.created_at, self.request.expires_at,
        )
        self.assertEqual(self.gate.verify(wrong_role, envelope).reason,
                         "APPROVER_ROLE_NOT_AUTHORIZED")

    def test_expired_request_and_excessive_ttl_are_rejected(self):
        expired = HumanApprovalRequest(
            "approval-expired", "POLICY_CHANGE", "policy", "c" * 64,
            "security-admin", "2026-12-12T07:00:00+00:00",
            "2026-12-12T07:59:59+00:00",
        )
        expired_envelope = self.sign(expired, "nonce-expired")
        self.assertEqual(self.gate.verify(expired, expired_envelope).reason,
                         "APPROVAL_REQUEST_EXPIRED")
        long_lived = HumanApprovalRequest(
            "approval-long", "POLICY_CHANGE", "policy", "d" * 64,
            "security-admin", "2026-12-12T07:00:00+00:00",
            "2026-12-12T12:00:00+00:00",
        )
        long_envelope = self.sign(long_lived, "nonce-long")
        self.assertEqual(self.gate.verify(long_lived, long_envelope).reason,
                         "APPROVAL_TTL_EXCEEDS_POLICY")


    def test_gate_refuses_process_local_replay_protection(self):
        ephemeral = Ed25519ProposalAuthenticator(
            {("human.admin", "admin-key-v1"): self.public_key},
            clock=lambda: self.now,
        )
        with self.assertRaisesRegex(ValueError, "durable replay store"):
            HumanApprovalGate(
                ephemeral,
                approver_roles={"human.admin": frozenset({"security-admin"})},
                clock=lambda: self.now,
            )

    def test_gate_requires_a_file_backed_replay_store(self):
        class LocalReplayStore:
            def reserve(self, specialist_id, key_id, nonce):
                return True

        sqlite_memory = SQLiteNonceStore(":memory:")
        self.addCleanup(sqlite_memory.close)
        self.assertTrue(self.nonce_store.is_file_backed)
        self.assertFalse(sqlite_memory.is_file_backed)
        self.assertTrue(self.authenticator.has_durable_replay_store)
        for store in (sqlite_memory, LocalReplayStore()):
            with self.subTest(store=type(store).__name__):
                authenticator = Ed25519ProposalAuthenticator(
                    {("human.admin", "admin-key-v1"): self.public_key},
                    nonce_store=store,
                    clock=lambda: self.now,
                )
                self.assertFalse(authenticator.has_durable_replay_store)
                with self.assertRaisesRegex(ValueError, "durable replay store"):
                    HumanApprovalGate(
                        authenticator,
                        approver_roles={"human.admin": frozenset({"security-admin"})},
                        clock=lambda: self.now,
                    )


if __name__ == "__main__":
    unittest.main()
