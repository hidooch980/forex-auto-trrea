"""Bounded concurrency/stress tests for the ASI↔MGX read-only gateway."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import tempfile
import unittest
from pathlib import Path

from asi_core import (
    ASIMGXGateway,
    Ed25519ProposalAuthenticator,
    Ed25519ProposalSigner,
    Ed25519TrustedReviewer,
    Ed25519TrustedKey,
    EvidenceLabel,
    MGXAnalysisPacket,
    MGXEvidence,
    MGXReadOnlyAdapter,
    SQLiteCouncilJournal,
    SQLiteNonceStore,
    SpecialistAccessBoundary,
    SpecialistGrant,
    SpecialistRegistry,
)

from asi_core.mgx_network import build_mgx_review_handler


class GatewayStressTests(unittest.TestCase):
    def setUp(self):
        self.now = lambda: datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        registry = SpecialistRegistry({"evidence:read", "analysis:propose"})
        registry.register("MGX", {"evidence:read", "analysis:propose"})
        grant = SpecialistGrant(
            "MGX",
            frozenset({"evidence:read", "analysis:propose"}),
            frozenset({"market:forex:EURUSD"}),
            frozenset({"quote-1"}),
        )
        self.boundary = SpecialistAccessBoundary(registry, (grant,))

    def packet(self, packet_id="stress-packet"):
        return MGXAnalysisPacket(
            packet_id, "FOREX", "EURUSD", "2026-12-12T08:00:00Z",
            "stress-fixture", "WAIT: stress fixture only", "medium", "WAIT",
            (MGXEvidence(
                "quote-1", "fixture", EvidenceLabel.OBSERVED,
                "2026-12-12T07:59:30Z", "synthetic test evidence",
            ),),
        )

    def test_network_handler_requires_file_backed_replay_at_both_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            file_store = SQLiteNonceStore(str(root / "network-nonces.db"))
            memory_store = SQLiteNonceStore(":memory:")
            journal = SQLiteCouncilJournal(str(root / "council.db"))
            try:
                _, public = Ed25519ProposalSigner.generate("MGX", "network-key")
                asi_signer, _ = Ed25519ProposalSigner.generate("ASI_CORE", "receipt-key")

                def make_auth(store):
                    return Ed25519ProposalAuthenticator(
                        {("MGX", "network-key"): public}, nonce_store=store, clock=self.now,
                    )

                adapter = MGXReadOnlyAdapter(self.boundary, clock=self.now)
                reviewer_scopes = {"test-reviewer": Ed25519TrustedReviewer("test-group", "support")}
                peer_specialists = {"a" * 64: "MGX"}

                def configure(mgx_store, reviewer_store):
                    return build_mgx_review_handler(
                        gateway=ASIMGXGateway(
                            adapter, mgx_authenticator=make_auth(mgx_store),
                            asi_signer=asi_signer, clock=self.now,
                        ),
                        reviewer_authenticator=make_auth(reviewer_store),
                        trusted_reviewers=reviewer_scopes,
                        peer_specialists=peer_specialists, journal=journal,
                    )

                for a, b in ((memory_store, file_store), (file_store, memory_store)):
                    with self.assertRaisesRegex(ValueError, "durable replay stores"):
                        configure(a, b)
                self.assertTrue(callable(configure(file_store, file_store)))
            finally:
                journal.close()
                memory_store.close()
                file_store.close()

    def test_sqlite_nonce_store_1000_parallel_reservations_are_unique(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteNonceStore(str(Path(directory) / "stress.sqlite3"))
            jobs = [f"nonce-{i}" for i in range(1000)]
            with ThreadPoolExecutor(max_workers=32) as pool:
                results = list(pool.map(
                    lambda nonce: store.reserve("MGX", "stress-key", nonce),
                    jobs,
                ))
            self.assertEqual(len(results), 1000)
            self.assertEqual(sum(results), 1000)
            # Race 256 identical reservations; exactly one may win.
            with ThreadPoolExecutor(max_workers=32) as pool:
                duplicates = list(pool.map(
                    lambda _: store.reserve("MGX", "stress-key", "one-shared-nonce"),
                    range(256),
                ))
            self.assertEqual(sum(duplicates), 1)
            store.close()

    def test_gateway_64_way_replay_race_accepts_exactly_one_request(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "gateway-replay.sqlite3")
            store = SQLiteNonceStore(db)
            adapter = MGXReadOnlyAdapter(
                self.boundary, clock=self.now, nonce_store=store,
            )
            mgx_signer, mgx_public = Ed25519ProposalSigner.generate(
                "MGX", "mgx-stress-key",
            )
            mgx_auth = Ed25519ProposalAuthenticator(
                {("MGX", "mgx-stress-key"): mgx_public},
                clock=self.now, nonce_store=store,
            )
            asi_signer, _ = Ed25519ProposalSigner.generate(
                "ASI_CORE", "asi-stress-receipt",
            )
            gateway = ASIMGXGateway(
                adapter, mgx_authenticator=mgx_auth,
                asi_signer=asi_signer, clock=self.now,
            )
            packet = self.packet()
            envelope = mgx_signer.sign(
                packet.packet_id, "one-replay-nonce", packet.observed_at,
                adapter.signing_manifest(packet), ("quote-1",),
            )
            with ThreadPoolExecutor(max_workers=32) as pool:
                responses = list(pool.map(
                    lambda _: gateway.handle(packet, envelope), range(64),
                ))
            accepted = [r for r in responses if r.status == "RECEIVED_FOR_REVIEW"]
            rejected = [r for r in responses if r.status == "REJECTED"]
            self.assertEqual(len(accepted), 1)
            self.assertEqual(len(rejected), 63)
            self.assertTrue(all(not r.execution_authorized for r in responses))
            self.assertTrue(all(r.decision_state == "NOT_EVALUATED" for r in responses))
            store.close()

    def test_500_unique_packet_ids_can_be_reserved_without_duplicate_acceptance(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteNonceStore(str(Path(directory) / "packet-load.sqlite3"))
            ids = [f"packet-{i}" for i in range(500)]
            with ThreadPoolExecutor(max_workers=32) as pool:
                results = list(pool.map(
                    lambda packet_id: store.reserve("MGX", "mgx-packet-v1", packet_id),
                    ids,
                ))
            self.assertEqual(sum(results), 500)
            with ThreadPoolExecutor(max_workers=32) as pool:
                replay_results = list(pool.map(
                    lambda packet_id: store.reserve("MGX", "mgx-packet-v1", packet_id),
                    ids,
                ))
            self.assertEqual(sum(replay_results), 0)
            store.close()


    def test_verifier_rejects_non_datetime_clock_without_crashing(self):
        signer, public = Ed25519ProposalSigner.generate("CLOCK", "clock-key")
        envelope = signer.sign(
            "clock-proposal", "clock-nonce", "2026-12-12T08:00:00+00:00",
            "clock test", ("clock-evidence",),
        )
        verifier = Ed25519ProposalAuthenticator(
            {("CLOCK", "clock-key"): public},
            clock=lambda: "not-a-datetime",
        )
        result = verifier.verify(envelope)
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "TIMEZONE_REQUIRED")
        self.assertFalse(result.execution_authorized)

    def test_verifier_rejects_naive_clock_without_crashing(self):
        signer, public = Ed25519ProposalSigner.generate("CLOCK2", "clock-key2")
        envelope = signer.sign(
            "clock-proposal-2", "clock-nonce-2",
            "2026-12-12T08:00:00+00:00", "clock test", ("clock-evidence-2",),
        )
        verifier = Ed25519ProposalAuthenticator(
            {("CLOCK2", "clock-key2"): public},
            clock=lambda: datetime(2026, 12, 12, 8, 0),
        )
        result = verifier.verify(envelope)
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "TIMEZONE_REQUIRED")

    def test_invalid_key_window_is_rejected_during_configuration(self):
        signer, public = Ed25519ProposalSigner.generate("CLOCK3", "clock-key3")
        with self.assertRaises(ValueError):
            Ed25519ProposalAuthenticator({
                ("CLOCK3", "clock-key3"): Ed25519TrustedKey(
                    public, "2026-12-31T00:00:00+00:00",
                    "2026-12-01T00:00:00+00:00", False,
                ),
            })


if __name__ == "__main__":
    unittest.main()
