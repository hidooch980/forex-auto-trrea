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
    EvidenceLabel,
    MGXAnalysisPacket,
    MGXEvidence,
    MGXReadOnlyAdapter,
    SQLiteNonceStore,
    SpecialistAccessBoundary,
    SpecialistGrant,
    SpecialistRegistry,
)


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


if __name__ == "__main__":
    unittest.main()
