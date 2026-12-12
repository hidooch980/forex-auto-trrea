import unittest
import sys
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from types import SimpleNamespace

from asi_core import Ed25519ProposalAuthenticator, Ed25519ProposalSigner, EvidenceLabel
from asi_core.mgx_adapter import MGXReadOnlyAdapter
from asi_core.mgx_export import MGXEvidenceMaterial, sign_central_dossier
from asi_core import (ASIMGXGateway, Ed25519TrustedReviewer, MGXReviewPipelineResult, SQLiteCouncilJournal, review_mgx_packet)
from asi_core import SpecialistRegistry, SpecialistGrant, SpecialistAccessBoundary

# The ASI package is installed in CI; MGX remains a sibling source tree.
MGX_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(MGX_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(MGX_REPO_ROOT))

from mgx.think_tank import CentralDossier, EvidencePacket, Stance, synthesize_dossier


class MGXCentralDossierExportTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc).isoformat()
        self.signer, public = Ed25519ProposalSigner.generate("MGX", "mgx-export-test")
        self.authenticator = Ed25519ProposalAuthenticator({
            ("MGX", "mgx-export-test"): public,
        })
        self.dossier = SimpleNamespace(
            dossier_id="dossier-EURUSD-001",
            instrument_id="EURUSD",
            hall_id="H01",
            as_of_utc=self.now,
            packet_count=3,
            departments_covered=("D01", "D02", "D03"),
            stances=("NEUTRAL",),
            disposition="RESEARCH_ONLY_HUMAN_REVIEW",
            status="READY_FOR_HUMAN_REVIEW",
            evidence_ids=("quote-1",),
            source_ids=("operator-feed",),
            unresolved_limitations=("No live feed verification",),
            governance_flags=(),
        )
        self.material = (
            MGXEvidenceMaterial(
                "quote-1", "operator-feed", EvidenceLabel.OBSERVED,
                self.now, "operator supplied quote evidence; not live-verified",
            ),
        )

    def test_dossier_export_is_signed_and_verifiable(self):
        packet, envelope = sign_central_dossier(
            self.dossier, self.material, signer=self.signer,
            asset_class="FOREX", nonce="export-nonce-1",
        )
        self.assertEqual(packet.packet_id, self.dossier.dossier_id)
        self.assertEqual(envelope.summary, MGXReadOnlyAdapter.signing_manifest(packet))
        self.assertTrue(self.authenticator.verify(envelope).accepted)
        self.assertFalse(self.authenticator.verify(envelope).execution_authorized)

    def test_export_rejects_missing_or_extra_evidence(self):
        bad = (MGXEvidenceMaterial(
            "invented-evidence", "operator-feed", EvidenceLabel.OBSERVED,
            self.now, "not part of dossier",
        ),)
        with self.assertRaises(ValueError):
            sign_central_dossier(
                self.dossier, bad, signer=self.signer,
                asset_class="FOREX", nonce="export-nonce-2",
            )

    def test_export_rejects_undeclared_source_and_future_evidence(self):
        undeclared = (MGXEvidenceMaterial(
            "quote-1", "unknown-source", EvidenceLabel.OBSERVED,
            self.now, "content",
        ),)
        with self.assertRaises(ValueError):
            sign_central_dossier(
                self.dossier, undeclared, signer=self.signer,
                asset_class="FOREX", nonce="export-nonce-3",
            )
        future = (MGXEvidenceMaterial(
            "quote-1", "operator-feed", EvidenceLabel.OBSERVED,
            "2999-01-01T00:00:00+00:00", "content",
        ),)
        with self.assertRaises(ValueError):
            sign_central_dossier(
                self.dossier, future, signer=self.signer,
                asset_class="FOREX", nonce="export-nonce-4",
            )

    def test_export_rejects_bad_asset_class_and_naive_time(self):
        with self.assertRaises(ValueError):
            sign_central_dossier(
                self.dossier, self.material, signer=self.signer,
                asset_class="UNKNOWN", nonce="export-nonce-5",
            )
        naive = SimpleNamespace(**vars(self.dossier))
        naive.as_of_utc = "2026-12-12T10:00:00"
        with self.assertRaises(ValueError):
            sign_central_dossier(
                naive, self.material, signer=self.signer,
                asset_class="FOREX", nonce="export-nonce-6",
            )


    def test_export_rejects_reordered_or_duplicate_dossier_references(self):
        second = MGXEvidenceMaterial(
            "quote-2", "operator-feed", EvidenceLabel.OBSERVED,
            self.now, "second observation",
        )
        reordered = SimpleNamespace(**vars(self.dossier))
        reordered.evidence_ids = ("quote-2", "quote-1")
        with self.assertRaises(ValueError):
            sign_central_dossier(
                reordered, (self.material[0], second), signer=self.signer,
                asset_class="FOREX", nonce="export-nonce-7",
            )
        duplicated = SimpleNamespace(**vars(self.dossier))
        duplicated.source_ids = ("operator-feed", "operator-feed")
        with self.assertRaises(ValueError):
            sign_central_dossier(
                duplicated, self.material, signer=self.signer,
                asset_class="FOREX", nonce="export-nonce-8",
            )

    def test_export_rejects_unknown_dossier_status_and_disposition(self):
        invalid = SimpleNamespace(**vars(self.dossier))
        invalid.status = "APPROVED_FOR_LIVE_TRADING"
        with self.assertRaises(ValueError):
            sign_central_dossier(
                invalid, self.material, signer=self.signer,
                asset_class="FOREX", nonce="export-invalid-status",
            )
        invalid = SimpleNamespace(**vars(self.dossier))
        invalid.disposition = "BUY_NOW"
        with self.assertRaises(ValueError):
            sign_central_dossier(
                invalid, self.material, signer=self.signer,
                asset_class="FOREX", nonce="export-invalid-disposition",
            )

    def test_export_rejects_malformed_dossier_metadata(self):
        invalid = SimpleNamespace(**vars(self.dossier))
        invalid.governance_flags = ("",)
        with self.assertRaises(ValueError):
            sign_central_dossier(
                invalid, self.material, signer=self.signer,
                asset_class="FOREX", nonce="export-nonce-9",
            )
        invalid = SimpleNamespace(**vars(self.dossier))
        invalid.status = None
        with self.assertRaises(ValueError):
            sign_central_dossier(
                invalid, self.material, signer=self.signer,
                asset_class="FOREX", nonce="export-nonce-10",
            )


    def _adapter(self):
        registry = SpecialistRegistry({"evidence:read", "analysis:propose"})
        registry.register("MGX", {"evidence:read", "analysis:propose"})
        grant = SpecialistGrant(
            "MGX", frozenset({"evidence:read", "analysis:propose"}),
            frozenset({"market:forex:EURUSD"}), frozenset({"quote-1"}),
        )
        return MGXReadOnlyAdapter(
            SpecialistAccessBoundary(registry, (grant,)),
            clock=lambda: datetime.fromisoformat(self.now),
        )

    def test_signed_dossier_packet_is_accepted_by_read_only_asi_adapter(self):
        packet, envelope = sign_central_dossier(
            self.dossier, self.material, signer=self.signer,
            asset_class="FOREX", nonce="export-intake-1",
        )
        result = self._adapter().ingest_signed(
            packet, envelope, authenticator=self.authenticator,
        )
        self.assertTrue(result.accepted)
        self.assertEqual(result.packet_id, self.dossier.dossier_id)
        self.assertFalse(result.execution_authorized)

    def test_signed_dossier_packet_rejects_post_signature_mutation(self):
        from dataclasses import replace
        packet, envelope = sign_central_dossier(
            self.dossier, self.material, signer=self.signer,
            asset_class="FOREX", nonce="export-intake-2",
        )
        changed = replace(packet, disposition="BUY_NOW")
        result = self._adapter().ingest_signed(
            changed, envelope, authenticator=self.authenticator,
        )
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "SIGNED_PACKET_BINDING_MISMATCH")
        self.assertFalse(result.execution_authorized)


    def test_real_mgx_central_dossier_flows_into_signed_asi_intake(self):
        packets = tuple(
            EvidencePacket(
                packet_id=f"packet-{department}",
                department_id=department,
                specialist_role_id=f"role-{department}",
                stance=Stance.NEUTRAL,
                evidence_ids=(f"evidence-{department}",),
                source_ids=("operator-supplied-fixture",),
                dataset_id="offline-fixture-v1",
                as_of_utc=self.now,
                quality_status="PASS",
            )
            for department in ("D01", "D02", "D03")
        )
        dossier = synthesize_dossier(
            dossier_id="real-central-dossier-EURUSD",
            instrument_id="EURUSD",
            hall_id="H01",
            as_of_utc=self.now,
            packets=packets,
            required_departments=("D01", "D02", "D03"),
            minimum_evidence_packets=3,
        )
        self.assertIsInstance(dossier, CentralDossier)
        self.assertEqual(dossier.status.value, "READY_FOR_HUMAN_REVIEW")
        material = tuple(
            MGXEvidenceMaterial(
                evidence_id=evidence_id,
                source="operator-supplied-fixture",
                label=EvidenceLabel.OBSERVED,
                observed_at=self.now,
                content=f"Offline test fixture for {evidence_id}; not live market data.",
            )
            for evidence_id in dossier.evidence_ids
        )
        packet, envelope = sign_central_dossier(
            dossier, material, signer=self.signer,
            asset_class="FOREX", nonce="real-central-dossier-intake",
        )
        registry = SpecialistRegistry({"evidence:read", "analysis:propose"})
        registry.register("MGX", {"evidence:read", "analysis:propose"})
        grant = SpecialistGrant(
            "MGX", frozenset({"evidence:read", "analysis:propose"}),
            frozenset({"market:forex:EURUSD"}), frozenset(dossier.evidence_ids),
        )
        adapter = MGXReadOnlyAdapter(
            SpecialistAccessBoundary(registry, (grant,)),
            clock=lambda: datetime.fromisoformat(self.now),
        )
        result = adapter.ingest_signed(
            packet, envelope, authenticator=self.authenticator,
        )
        self.assertTrue(result.accepted, result.reason)
        self.assertEqual(result.evidence and tuple(x.evidence_id for x in result.evidence),
                         dossier.evidence_ids)
        self.assertFalse(result.execution_authorized)


    def test_real_mgx_dossier_reaches_conflict_preserving_council_and_durable_journal(self):
        packets = tuple(
            EvidencePacket(
                packet_id=f"journal-packet-{department}",
                department_id=department,
                specialist_role_id=f"journal-role-{department}",
                stance=Stance.NEUTRAL,
                evidence_ids=(f"journal-evidence-{department}",),
                source_ids=("offline-review-fixture",),
                dataset_id="offline-fixture-v2",
                as_of_utc=self.now,
                quality_status="PASS",
            )
            for department in ("D01", "D02", "D03")
        )
        dossier = synthesize_dossier(
            dossier_id="journal-central-dossier-EURUSD",
            instrument_id="EURUSD",
            hall_id="H01",
            as_of_utc=self.now,
            packets=packets,
            required_departments=("D01", "D02", "D03"),
            minimum_evidence_packets=3,
        )
        material = tuple(
            MGXEvidenceMaterial(
                evidence_id=evidence_id, source="offline-review-fixture",
                label=EvidenceLabel.OBSERVED, observed_at=self.now,
                content=f"Offline fixture only: {evidence_id}",
            )
            for evidence_id in dossier.evidence_ids
        )
        packet, mgx_envelope = sign_central_dossier(
            dossier, material, signer=self.signer,
            asset_class="FOREX", nonce="journal-mgx-nonce",
        )
        registry = SpecialistRegistry({"evidence:read", "analysis:propose"})
        registry.register("MGX", {"evidence:read", "analysis:propose"})
        grant = SpecialistGrant(
            "MGX", frozenset({"evidence:read", "analysis:propose"}),
            frozenset({"market:forex:EURUSD"}), frozenset(dossier.evidence_ids),
        )
        adapter = MGXReadOnlyAdapter(
            SpecialistAccessBoundary(registry, (grant,)),
            clock=lambda: datetime.fromisoformat(self.now),
        )
        asi_signer, _ = Ed25519ProposalSigner.generate("ASI_CORE", "asi-dossier-receipt")
        gateway = ASIMGXGateway(
            adapter, mgx_authenticator=self.authenticator,
            asi_signer=asi_signer,
            clock=lambda: datetime.fromisoformat(self.now),
        )
        tech_signer, tech_public = Ed25519ProposalSigner.generate("ASI_TECH", "dossier-tech-v1")
        risk_signer, risk_public = Ed25519ProposalSigner.generate("ASI_RISK", "dossier-risk-v1")
        reviewer_auth = Ed25519ProposalAuthenticator({
            ("ASI_TECH", "dossier-tech-v1"): tech_public,
            ("ASI_RISK", "dossier-risk-v1"): risk_public,
        }, clock=lambda: datetime.fromisoformat(self.now))
        reviewer_envelopes = (
            tech_signer.sign(
                packet.packet_id, "dossier-tech-nonce", self.now,
                "Technical review supports keeping the dossier for human review",
                tuple(dossier.evidence_ids),
            ),
            risk_signer.sign(
                packet.packet_id, "dossier-risk-nonce", self.now,
                "Risk review challenges the sufficiency of independent evidence",
                tuple(dossier.evidence_ids),
            ),
        )
        trusted = {
            "ASI_TECH": Ed25519TrustedReviewer("technical-review", "SUPPORT"),
            "ASI_RISK": Ed25519TrustedReviewer("risk-review", "CHALLENGE"),
        }
        with tempfile.TemporaryDirectory() as directory:
            journal = SQLiteCouncilJournal(str(Path(directory) / "council.sqlite3"))
            result = review_mgx_packet(
                packet, mgx_envelope, reviewer_envelopes,
                gateway=gateway, reviewer_authenticator=reviewer_auth,
                trusted_reviewers=trusted, journal=journal,
            )
            self.assertTrue(result.accepted, result.reason)
            self.assertTrue(result.durable)
            self.assertEqual(result.council_intake.result.status, "CONFLICTED")
            self.assertEqual(result.journal_record.packet_id, packet.packet_id)
            self.assertEqual(journal.records()[0].status, "CONFLICTED")
            self.assertTrue(journal.verify())
            self.assertFalse(result.execution_authorized)
            self.assertFalse(result.gateway_response.execution_authorized)
            journal.close()

if __name__ == "__main__":
    unittest.main()
