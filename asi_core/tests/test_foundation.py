import unittest

from asi_core import (
    ActionClass, Claim, EvidenceLedger, PlanStep, SpecialistProposal,
    SpecialistRegistry, build_plan, combine_proposals, detect_conflicts,
    evaluate_action, EvidenceLabel, EvidenceRecord,
    Hypothesis, assess_hypotheses,
    KnowledgeNode, KnowledgeEdge, KnowledgeGraph,
    ReviewOpinion, review_claim,
    BenchmarkCase, run_benchmark, compare_reports,
    EpisodicMemory, MemoryEpisode, MemorySnapshot,
    CauseAssessment, LearningCorrection, CorrectionJournal, find_repeated_errors,
    PromotionGate, SpecialistOperation, SpecialistGrant, SpecialistRequest,
    SpecialistAccessBoundary, MGXEvidence, MGXAnalysisPacket, MGXReadOnlyAdapter,
)


class SpecialistAccessTests(unittest.TestCase):
    def make_boundary(self):
        registry = SpecialistRegistry({
            "evidence:read", "analysis:propose", "tool:news", "policy:write",
        })
        registry.register("MGX", {"evidence:read", "analysis:propose", "tool:news"})
        grant = SpecialistGrant(
            "MGX", frozenset({"evidence:read", "analysis:propose", "tool:news"}),
            frozenset({"forex:EURUSD"}), frozenset({"quote-1", "news-1"}),
        )
        return SpecialistAccessBoundary(registry, (grant,))

    def test_allowed_read_and_proposal_are_scoped_and_non_executing(self):
        boundary = self.make_boundary()
        read = boundary.authorize(SpecialistRequest(
            "MGX", SpecialistOperation.READ_EVIDENCE, "forex:EURUSD", ("quote-1",),
        ))
        proposal = boundary.authorize(SpecialistRequest(
            "MGX", SpecialistOperation.SUBMIT_PROPOSAL, "forex:EURUSD", ("quote-1",),
        ))
        self.assertTrue(read.allowed)
        self.assertTrue(proposal.allowed)
        self.assertFalse(proposal.execution_authorized)
        self.assertEqual(proposal.permitted_evidence_ids, ("quote-1",))

    def test_cross_scope_and_ungranted_evidence_are_denied(self):
        boundary = self.make_boundary()
        scope = boundary.authorize(SpecialistRequest(
            "MGX", SpecialistOperation.READ_EVIDENCE, "crypto:BTCUSD", ("quote-1",),
        ))
        evidence = boundary.authorize(SpecialistRequest(
            "MGX", SpecialistOperation.READ_EVIDENCE, "forex:EURUSD", ("secret-2",),
        ))
        self.assertFalse(scope.allowed)
        self.assertEqual(scope.reason, "SCOPE_NOT_GRANTED")
        self.assertFalse(evidence.allowed)
        self.assertEqual(evidence.reason, "EVIDENCE_OUTSIDE_GRANT")

    def test_tool_policy_mutation_and_execution_are_denied(self):
        boundary = self.make_boundary()
        for operation in (
            SpecialistOperation.CALL_TOOL,
            SpecialistOperation.MUTATE_POLICY,
            SpecialistOperation.EXECUTE_ACTION,
        ):
            decision = boundary.authorize(SpecialistRequest(
                "MGX", operation, "forex:EURUSD",
            ))
            self.assertFalse(decision.allowed)
            self.assertFalse(decision.execution_authorized)
            self.assertEqual(decision.reason, "OPERATION_NOT_IMPLEMENTED_OR_DENIED")

    def test_unknown_specialist_and_missing_grant_fail_closed(self):
        boundary = self.make_boundary()
        unknown = boundary.authorize(SpecialistRequest(
            "UNKNOWN", SpecialistOperation.READ_EVIDENCE, "forex:EURUSD", ("quote-1",),
        ))
        self.assertFalse(unknown.allowed)
        self.assertEqual(unknown.reason, "SPECIALIST_NOT_REGISTERED")
        registry = SpecialistRegistry({"evidence:read"})
        registry.register("NO-GRANT", {"evidence:read"})
        ungranted = SpecialistAccessBoundary(registry, ())
        decision = ungranted.authorize(SpecialistRequest(
            "NO-GRANT", SpecialistOperation.READ_EVIDENCE, "forex:EURUSD", ("quote-1",),
        ))
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "NO_EXPLICIT_GRANT")

    def test_proposal_envelope_rejects_spoofing_and_out_of_scope_evidence(self):
        boundary = self.make_boundary()
        valid = boundary.validate_proposal(
            "MGX", SpecialistProposal("MGX", "wait for confirmation", ("quote-1",)),
        )
        spoofed = boundary.validate_proposal(
            "MGX", SpecialistProposal("OTHER", "approve trade", ("quote-1",)),
        )
        leaked = boundary.validate_proposal(
            "MGX", SpecialistProposal("MGX", "use secret evidence", ("secret-2",)),
        )
        self.assertTrue(valid.allowed)
        self.assertFalse(valid.execution_authorized)
        self.assertFalse(spoofed.allowed)
        self.assertEqual(spoofed.reason, "SPECIALIST_IDENTITY_MISMATCH")
        self.assertFalse(leaked.allowed)
        self.assertEqual(leaked.reason, "EVIDENCE_OUTSIDE_GRANT")
        invalid_meta = boundary.validate_proposal(
            "MGX", SpecialistProposal("MGX", "summary", ("quote-1",), uncertainty="x" * 129),
        )
        self.assertFalse(invalid_meta.allowed)
        self.assertEqual(invalid_meta.reason, "INVALID_PROPOSAL_METADATA")

    def test_grants_cannot_expand_registry_capabilities(self):
        registry = SpecialistRegistry({"evidence:read"})
        registry.register("MGX", {"evidence:read"})
        overbroad = SpecialistGrant(
            "MGX", frozenset({"evidence:read", "policy:write"}),
            frozenset({"forex:EURUSD"}), frozenset({"quote-1"}),
        )
        with self.assertRaises(ValueError):
            SpecialistAccessBoundary(registry, (overbroad,))
        ghost = SpecialistGrant(
            "GHOST", frozenset({"evidence:read"}),
            frozenset({"forex:EURUSD"}), frozenset({"quote-1"}),
        )
        with self.assertRaises(ValueError):
            SpecialistAccessBoundary(registry, (ghost,))

    def test_invalid_or_mutable_request_rejected(self):
        boundary = self.make_boundary()
        decision = boundary.authorize(SpecialistRequest(
            "MGX", SpecialistOperation.READ_EVIDENCE, "forex:EURUSD", ["quote-1"],
        ))
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "EVIDENCE_IDS_MUST_BE_IMMUTABLE")
        invalid_name = boundary.authorize(SpecialistRequest(
            [], SpecialistOperation.READ_EVIDENCE, "forex:EURUSD", ("quote-1",),
        ))
        self.assertFalse(invalid_name.allowed)
        self.assertEqual(invalid_name.reason, "INVALID_SPECIALIST_NAME")
        with self.assertRaises(TypeError):
            SpecialistGrant("MGX", {"evidence:read"}, frozenset(), frozenset())


class MGXReadOnlyAdapterTests(unittest.TestCase):
    def make_adapter(self):
        registry = SpecialistRegistry({"evidence:read", "analysis:propose"})
        registry.register("MGX", {"evidence:read", "analysis:propose"})
        grant = SpecialistGrant(
            "MGX", frozenset({"evidence:read", "analysis:propose"}),
            frozenset({"market:forex:EURUSD", "market:crypto:BTCUSD"}),
            frozenset({"quote-1", "news-1"}),
        )
        from datetime import datetime, timezone
        return MGXReadOnlyAdapter(
            SpecialistAccessBoundary(registry, (grant,)),
            clock=lambda: datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc),
        )

    def make_packet(self, **changes):
        values = {
            "packet_id": "packet-001", "asset_class": "FOREX", "symbol": "EURUSD",
            "observed_at": "2026-12-12T08:00:00Z",
            "source": "MGX-analysis-export",
            "summary": "WAIT: confirmation is insufficient",
            "uncertainty": "medium", "disposition": "WAIT",
            "evidence": (
                MGXEvidence("quote-1", "fixture-feed", EvidenceLabel.OBSERVED,
                            "2026-12-12T07:59:30Z", "fixture quote observation"),
            ),
        }
        values.update(changes)
        return MGXAnalysisPacket(**values)

    def test_valid_packet_is_translated_without_execution_authority(self):
        result = self.make_adapter().ingest(self.make_packet())
        self.assertTrue(result.accepted)
        self.assertEqual(result.reason, "READ_ONLY_PACKET_ACCEPTED")
        self.assertEqual(result.proposal.specialist, "MGX")
        self.assertEqual(result.proposal.disposition, "WAIT")
        self.assertEqual(len(result.evidence), 1)
        self.assertEqual(result.packet_id, "packet-001")
        self.assertFalse(result.execution_authorized)
        replay = self.make_adapter().ingest(self.make_packet())
        self.assertTrue(replay.accepted)
        self.assertEqual(replay.packet_id, "packet-001")

    def test_replay_is_rejected_by_same_adapter_instance(self):
        adapter = self.make_adapter()
        packet = self.make_packet()
        self.assertTrue(adapter.ingest(packet).accepted)
        replay = adapter.ingest(packet)
        self.assertFalse(replay.accepted)
        self.assertEqual(replay.reason, "DUPLICATE_PACKET_ID")

    def test_unknown_asset_or_symbol_is_rejected(self):
        adapter = self.make_adapter()
        self.assertEqual(adapter.ingest(self.make_packet(asset_class="STOCK")).reason,
                         "UNSUPPORTED_ASSET_CLASS")
        self.assertEqual(adapter.ingest(self.make_packet(symbol="EUR/USD")).reason,
                         "INVALID_SYMBOL")
        self.assertEqual(adapter.ingest(self.make_packet(asset_class=[])).reason,
                         "UNSUPPORTED_ASSET_CLASS")
        self.assertEqual(adapter.ingest(self.make_packet(symbol=[])).reason,
                         "INVALID_SYMBOL")

    def test_packet_cannot_escape_symbol_scope_or_evidence_grant(self):
        adapter = self.make_adapter()
        other_symbol = adapter.ingest(self.make_packet(symbol="GBPUSD"))
        self.assertFalse(other_symbol.accepted)
        self.assertEqual(other_symbol.reason, "SCOPE_NOT_GRANTED")
        leaked = adapter.ingest(self.make_packet(evidence=(
            MGXEvidence("secret-9", "private", EvidenceLabel.OBSERVED,
                        "2026-12-12T07:59:30Z", "not granted"),
        )))
        self.assertFalse(leaked.accepted)
        self.assertEqual(leaked.reason, "EVIDENCE_OUTSIDE_GRANT")

    def test_invalid_or_duplicate_evidence_is_rejected(self):
        adapter = self.make_adapter()
        duplicate = MGXEvidence(
            "quote-1", "fixture-feed", EvidenceLabel.OBSERVED,
            "2026-12-12T07:59:30Z", "duplicate",
        )
        result = adapter.ingest(self.make_packet(evidence=(
            self.make_packet().evidence[0], duplicate,
        )))
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "DUPLICATE_EVIDENCE_ID")
        bad_time = adapter.ingest(self.make_packet(observed_at="2026-12-12T08:00:00"))
        self.assertFalse(bad_time.accepted)
        self.assertEqual(bad_time.reason, "PACKET_TIMESTAMP_REQUIRES_TIMEZONE")

    def test_non_packet_input_is_rejected(self):
        result = self.make_adapter().ingest({"symbol": "EURUSD"})
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "INVALID_PACKET_TYPE")
        self.assertFalse(result.execution_authorized)




    def test_signed_mgx_packet_binds_all_metadata_and_evidence_content(self):
        from dataclasses import replace
        from asi_core import Ed25519ProposalSigner, Ed25519ProposalAuthenticator
        adapter = self.make_adapter()
        packet = self.make_packet()
        signer, public = Ed25519ProposalSigner.generate("MGX", "mgx-packet-v1")
        envelope = signer.sign(
            packet.packet_id, "signed-packet-nonce",
            packet.observed_at, adapter.signing_manifest(packet),
            tuple(item.evidence_id for item in packet.evidence),
        )
        verifier = Ed25519ProposalAuthenticator({("MGX", "mgx-packet-v1"): public})
        accepted = adapter.ingest_signed(packet, envelope, authenticator=verifier)
        self.assertTrue(accepted.accepted)
        self.assertFalse(accepted.execution_authorized)

        altered = replace(packet, summary="altered after signature")
        signer2, public2 = Ed25519ProposalSigner.generate("MGX", "mgx-packet-v2")
        verifier2 = Ed25519ProposalAuthenticator({("MGX", "mgx-packet-v2"): public2})
        altered_envelope = signer2.sign(
            packet.packet_id, "signed-packet-nonce-2",
            packet.observed_at, adapter.signing_manifest(packet),
            tuple(item.evidence_id for item in packet.evidence),
        )
        rejected = adapter.ingest_signed(altered, altered_envelope, authenticator=verifier2)
        self.assertFalse(rejected.accepted)
        self.assertEqual(rejected.reason, "SIGNED_PACKET_BINDING_MISMATCH")

    def test_signed_mgx_packet_rejects_wrong_key_and_replay(self):
        from asi_core import Ed25519ProposalSigner, Ed25519ProposalAuthenticator
        packet = self.make_packet()
        adapter = self.make_adapter()
        signer, public = Ed25519ProposalSigner.generate("MGX", "mgx-key")
        envelope = signer.sign(
            packet.packet_id, "packet-replay-nonce", packet.observed_at,
            adapter.signing_manifest(packet),
            tuple(item.evidence_id for item in packet.evidence),
        )
        wrong = Ed25519ProposalAuthenticator({("OTHER", "mgx-key"): public})
        self.assertEqual(
            adapter.ingest_signed(packet, envelope, authenticator=wrong).reason,
            "SIGNATURE_UNKNOWN_OR_REVOKED_KEY",
        )
        verifier = Ed25519ProposalAuthenticator({("MGX", "mgx-key"): public})
        self.assertTrue(adapter.ingest_signed(packet, envelope, authenticator=verifier).accepted)
        # New adapter shares the verifier's replay cache; duplicate nonce is rejected before ingestion.
        replay_adapter = self.make_adapter()
        replay = replay_adapter.ingest_signed(packet, envelope, authenticator=verifier)
        self.assertEqual(replay.reason, "SIGNATURE_REPLAY_DETECTED")

    def test_packet_and_evidence_freshness_fail_closed(self):
        from datetime import datetime, timezone
        now = lambda: datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        adapter = self.make_adapter()
        stale = adapter.ingest(self.make_packet(
            packet_id="stale-packet",
            observed_at="2026-12-12T07:00:00Z",
        ))
        self.assertEqual(stale.reason, "STALE_PACKET")
        future = adapter.ingest(self.make_packet(
            packet_id="future-packet",
            observed_at="2026-12-12T08:01:00Z",
        ))
        self.assertEqual(future.reason, "FUTURE_DATED_PACKET")
        stale_evidence = adapter.ingest(self.make_packet(
            packet_id="stale-evidence",
            evidence=(MGXEvidence(
                "quote-1", "fixture-feed", EvidenceLabel.OBSERVED,
                "2026-12-12T07:00:00Z", "old observation",
            ),),
        ))
        self.assertEqual(stale_evidence.reason, "STALE_EVIDENCE")

    def test_durable_packet_replay_is_rejected_across_adapter_instances(self):
        import tempfile
        from pathlib import Path
        from asi_core import SQLiteNonceStore
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "mgx-packets.sqlite3")
            store1 = SQLiteNonceStore(database)
            first = MGXReadOnlyAdapter(
                self.make_adapter()._boundary,
                clock=lambda: __import__("datetime").datetime(2026, 12, 12, 8, 0,
                    tzinfo=__import__("datetime").timezone.utc),
                nonce_store=store1,
            )
            packet = self.make_packet(packet_id="durable-packet")
            self.assertTrue(first.ingest(packet).accepted)
            store1.close()
            store2 = SQLiteNonceStore(database)
            second = MGXReadOnlyAdapter(
                self.make_adapter()._boundary,
                clock=lambda: __import__("datetime").datetime(2026, 12, 12, 8, 0,
                    tzinfo=__import__("datetime").timezone.utc),
                nonce_store=store2,
            )
            self.assertEqual(second.ingest(packet).reason, "DUPLICATE_PACKET_ID")
            store2.close()


    def test_asi_mgx_gateway_returns_signed_non_authorizing_receipt(self):
        from datetime import datetime, timezone
        from asi_core import (
            ASIMGXGateway, Ed25519ProposalSigner, Ed25519ProposalAuthenticator,
        )
        fixed = lambda: datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        adapter = self.make_adapter()
        packet = self.make_packet()
        mgx_signer, mgx_public = Ed25519ProposalSigner.generate("MGX", "mgx-gateway-key")
        mgx_auth = Ed25519ProposalAuthenticator(
            {("MGX", "mgx-gateway-key"): mgx_public}, clock=fixed,
        )
        envelope = mgx_signer.sign(
            packet.packet_id, "gateway-request-nonce", packet.observed_at,
            adapter.signing_manifest(packet),
            tuple(item.evidence_id for item in packet.evidence),
        )
        asi_signer, asi_public = Ed25519ProposalSigner.generate("ASI_CORE", "asi-receipt-key")
        gateway = ASIMGXGateway(
            adapter, mgx_authenticator=mgx_auth, asi_signer=asi_signer, clock=fixed,
        )
        response = gateway.handle(packet, envelope)
        self.assertEqual(response.status, "RECEIVED_FOR_REVIEW")
        self.assertEqual(response.decision_state, "NOT_EVALUATED")
        self.assertFalse(response.execution_authorized)
        self.assertEqual(response.signature.specialist_id, "ASI_CORE")
        self.assertEqual(response.signature.proposal_id, packet.packet_id)
        self.assertIsNotNone(response.proposal)
        self.assertEqual(response.proposal.specialist, "MGX")
        self.assertEqual(response.proposal.disposition, "WAIT")
        self.assertEqual(tuple(item.evidence_id for item in response.evidence), ("quote-1",))
        self.assertTrue(response.proposal_digest)
        self.assertEqual(
            response.signature.summary,
            gateway.response_manifest(
                response.request_id, response.status, response.reason,
                response.decision_state, False, response.issued_at,
                response.proposal_digest,
            ),
        )
        self.assertEqual(response.signature.evidence_ids, ("quote-1",))
        asi_verifier = Ed25519ProposalAuthenticator(
            {("ASI_CORE", "asi-receipt-key"): asi_public}, clock=fixed,
        )
        verified = asi_verifier.verify(response.signature)
        self.assertTrue(verified.accepted)
        self.assertFalse(verified.execution_authorized)

    def test_asi_mgx_gateway_signs_rejection_without_claiming_review(self):
        from datetime import datetime, timezone
        from asi_core import (
            ASIMGXGateway, Ed25519ProposalSigner, Ed25519ProposalAuthenticator,
        )
        fixed = lambda: datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        adapter = self.make_adapter()
        packet = self.make_packet()
        mgx_signer, mgx_public = Ed25519ProposalSigner.generate("MGX", "mgx-gateway-key")
        mgx_auth = Ed25519ProposalAuthenticator(
            {("MGX", "mgx-gateway-key"): mgx_public}, clock=fixed,
        )
        envelope = mgx_signer.sign(
            packet.packet_id, "gateway-reject-nonce", packet.observed_at,
            adapter.signing_manifest(packet),
            tuple(item.evidence_id for item in packet.evidence),
        )
        asi_signer, asi_public = Ed25519ProposalSigner.generate("ASI_CORE", "asi-receipt-key")
        gateway = ASIMGXGateway(
            adapter, mgx_authenticator=mgx_auth, asi_signer=asi_signer, clock=fixed,
        )
        # Tampering after signature is rejected; the rejection receipt is still signed.
        from dataclasses import replace
        response = gateway.handle(
            replace(packet, summary="tampered"), envelope,
        )
        self.assertEqual(response.status, "REJECTED")
        self.assertEqual(response.reason, "SIGNED_PACKET_BINDING_MISMATCH")
        self.assertEqual(response.decision_state, "NOT_EVALUATED")
        self.assertIsNone(response.proposal)
        self.assertEqual(response.proposal_digest, "")
        verifier = Ed25519ProposalAuthenticator(
            {("ASI_CORE", "asi-receipt-key"): asi_public}, clock=fixed,
        )
        self.assertTrue(verifier.verify(response.signature).accepted)
        self.assertFalse(response.execution_authorized)

    def test_asi_mgx_gateway_requires_asi_core_response_signer(self):
        from asi_core import ASIMGXGateway, Ed25519ProposalSigner, Ed25519ProposalAuthenticator
        adapter = self.make_adapter()
        mgx_signer, mgx_public = Ed25519ProposalSigner.generate("MGX", "mgx-key")
        mgx_auth = Ed25519ProposalAuthenticator({("MGX", "mgx-key"): mgx_public})
        wrong_signer, _ = Ed25519ProposalSigner.generate("OTHER", "other-key")
        with self.assertRaises(ValueError):
            ASIMGXGateway(
                adapter, mgx_authenticator=mgx_auth, asi_signer=wrong_signer,
            )


class PolicyTests(unittest.TestCase):
    def test_analysis_is_allowed(self):
        decision = evaluate_action(ActionClass.ANALYSIS)
        self.assertTrue(decision.allowed)
        self.assertFalse(decision.requires_human_approval)

    def test_financial_execution_is_denied_even_with_approval_flag(self):
        decision = evaluate_action(ActionClass.FINANCIAL_EXECUTION, human_approved=True)
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_human_approval)

    def test_policy_change_is_denied_by_default(self):
        self.assertFalse(evaluate_action(ActionClass.POLICY_CHANGE).allowed)


class OrchestratorTests(unittest.TestCase):
    def test_empty_input_is_not_consensus(self):
        result = combine_proposals([])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertFalse(result["consensus"])
        self.assertFalse(result["execution_authorized"])

    def test_proposals_are_not_execution_authority(self):
        result = combine_proposals([
            SpecialistProposal("MGX", "WAIT", ("evidence-1",), "medium", "WAIT")
        ])
        self.assertEqual(result["status"], "proposal_review")
        self.assertFalse(result["consensus"])
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(result["proposals"][0]["specialist"], "MGX")


class LedgerTests(unittest.TestCase):
    def test_hash_chain_verifies(self):
        ledger = EvidenceLedger()
        ledger.append("observation", {"label": "OBSERVED", "value": "sample"})
        ledger.append("assessment", {"label": "DERIVED", "method": "test"})
        self.assertTrue(ledger.verify())
        self.assertEqual(len(ledger.events), 2)

    def test_nested_input_and_returned_event_cannot_mutate_stored_record(self):
        ledger = EvidenceLedger()
        source = {"nested": {"value": 1}}
        returned = ledger.append("observation", source)
        source["nested"]["value"] = 2
        returned.payload["nested"]["value"] = 3
        exposed = ledger.events
        exposed[0].payload["nested"]["value"] = 4
        self.assertTrue(ledger.verify())
        self.assertEqual(ledger.events[0].payload["nested"]["value"], 1)

    def test_non_json_and_nan_payloads_are_rejected(self):
        ledger = EvidenceLedger()
        with self.assertRaises((TypeError, ValueError)):
            ledger.append("bad", {"value": object()})
        with self.assertRaises(ValueError):
            ledger.append("bad", {"value": float("nan")})
        self.assertEqual(len(ledger.events), 0)

    def test_invalid_event_rejected(self):
        with self.assertRaises(ValueError):
            EvidenceLedger().append(" ", {})


class EvidenceTests(unittest.TestCase):
    def test_freshness_requires_timezone_and_marks_stale_data(self):
        from datetime import datetime, timezone, timedelta
        record = EvidenceRecord(
            "e-1", "official-source", EvidenceLabel.OBSERVED,
            "2026-12-12T00:00:00Z", "sample quote",
        )
        self.assertEqual(
            record.freshness(as_of=datetime(2026, 12, 12, 0, 0, 30, tzinfo=timezone.utc),
                             max_age_seconds=60),
            "FRESH",
        )
        self.assertEqual(
            record.freshness(as_of=datetime(2026, 12, 12, 0, 2, tzinfo=timezone.utc),
                             max_age_seconds=60),
            "STALE",
        )
        with self.assertRaises(ValueError):
            record.freshness(as_of=datetime(2026, 12, 12), max_age_seconds=60)

    def test_future_timestamp_is_unknown_and_naive_observation_rejected(self):
        from datetime import datetime, timezone
        future = EvidenceRecord(
            "e-2", "source", EvidenceLabel.DERIVED,
            "2026-12-13T00:00:00+00:00", "derived",
        )
        self.assertEqual(
            future.freshness(as_of=datetime(2026, 12, 12, tzinfo=timezone.utc),
                             max_age_seconds=60),
            "UNKNOWN",
        )
        with self.assertRaises(ValueError):
            EvidenceRecord("e-3", "source", EvidenceLabel.OBSERVED,
                           "2026-12-12T00:00:00", "bad timestamp")


class ReasoningTests(unittest.TestCase):
    def test_assessment_counts_only_fresh_observed_or_derived_evidence(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        evidence = {
            "fresh": EvidenceRecord("fresh", "source-A", EvidenceLabel.OBSERVED,
                                    "2026-12-11T23:59:00Z", "fact"),
            "assumption": EvidenceRecord("assumption", "source-B", EvidenceLabel.ASSUMPTION,
                                         "2026-12-11T23:59:00Z", "untested"),
            "stale": EvidenceRecord("stale", "source-C", EvidenceLabel.DERIVED,
                                    "2026-12-11T00:00:00Z", "old"),
        }
        result = assess_hypotheses([
            Hypothesis("h1", "testable statement",
                       ("fresh", "assumption", "stale", "missing"),
                       ("unverified premise",))
        ], evidence, as_of=now, max_age_seconds=3600)[0]
        self.assertEqual(result.status, "PARTIAL_EVIDENCE")
        self.assertEqual(result.usable_evidence_ids, ("fresh",))
        self.assertIn(("assumption", "ASSUMPTION"), result.excluded_evidence)
        self.assertIn(("stale", "STALE"), result.excluded_evidence)
        self.assertIn(("missing", "MISSING"), result.excluded_evidence)
        self.assertTrue(any("does not prove" in item for item in result.limitations))

    def test_no_evidence_is_insufficient_and_naive_time_rejected(self):
        from datetime import datetime
        with self.assertRaises(ValueError):
            assess_hypotheses([Hypothesis("h", "claim", ())], {},
                              as_of=datetime(2026, 12, 12), max_age_seconds=60)
        from datetime import timezone
        result = assess_hypotheses(
            [Hypothesis("h", "claim", ("missing",))], {},
            as_of=datetime(2026, 12, 12, tzinfo=timezone.utc),
            max_age_seconds=60,
        )[0]
        self.assertEqual(result.status, "INSUFFICIENT_EVIDENCE")
        self.assertFalse(result.usable_evidence_ids)


class KnowledgeGraphTests(unittest.TestCase):
    def make_graph(self):
        graph = KnowledgeGraph()
        graph.add_node(KnowledgeNode("asset:EURUSD", "ASSET", "EUR/USD"))
        graph.add_node(KnowledgeNode("hypothesis:h1", "HYPOTHESIS", "Bullish structure"))
        graph.add_node(KnowledgeNode("evidence:e1", "EVIDENCE", "Fresh observed quote", ("e1",)))
        graph.add_edge(KnowledgeEdge("asset:EURUSD", "ABOUT", "hypothesis:h1"))
        return graph

    def test_graph_rejects_unknown_edges_and_duplicate_nodes(self):
        graph = self.make_graph()
        with self.assertRaises(ValueError):
            graph.add_edge(KnowledgeEdge("asset:EURUSD", "SUPPORTED_BY", "hypothesis:h1"))
        with self.assertRaises(ValueError):
            graph.add_node(KnowledgeNode("asset:EURUSD", "ASSET", "duplicate"))
        with self.assertRaises(ValueError):
            graph.add_edge(KnowledgeEdge("asset:EURUSD", "ABOUT", "missing"))

    def test_traversal_is_deterministic_and_bounded(self):
        graph = self.make_graph()
        graph.add_edge(KnowledgeEdge("hypothesis:h1", "REFERENCES", "evidence:e1"))
        self.assertEqual(graph.traverse("asset:EURUSD", max_hops=2),
                         ("asset:EURUSD", "hypothesis:h1", "evidence:e1"))
        self.assertEqual(graph.traverse("asset:EURUSD", max_hops=2, max_nodes=2),
                         ("asset:EURUSD", "hypothesis:h1"))
        with self.assertRaises(ValueError):
            graph.traverse("asset:EURUSD", max_hops=-1)

    def test_self_loop_and_duplicate_edge_rejected(self):
        graph = self.make_graph()
        edge = KnowledgeEdge("asset:EURUSD", "ABOUT", "hypothesis:h1")
        with self.assertRaises(ValueError):
            graph.add_edge(KnowledgeEdge("asset:EURUSD", "ABOUT", "asset:EURUSD"))
        with self.assertRaises(ValueError):
            graph.add_edge(edge)


class CouncilTests(unittest.TestCase):
    def opinions(self, second_position="SUPPORT"):
        return [
            ReviewOpinion("reviewer-A", "group-A", "claim-1", "SUPPORT", ("e1",)),
            ReviewOpinion("reviewer-B", "group-B", "claim-1", second_position, ("e2",)),
        ]

    def test_unanimous_support_never_authorizes_execution(self):
        result = review_claim(self.opinions(), available_evidence_ids={"e1", "e2"})
        self.assertEqual(result.status, "UNANIMOUS_SUPPORT_REQUIRES_EXTERNAL_REVIEW")
        self.assertFalse(result.execution_authorized)

    def test_disagreement_is_preserved_without_majority_override(self):
        result = review_claim(self.opinions("CHALLENGE"), available_evidence_ids={"e1", "e2"})
        self.assertEqual(result.status, "CONFLICTED")
        self.assertFalse(result.execution_authorized)

    def test_missing_evidence_and_duplicate_independence_fail_closed(self):
        result = review_claim(self.opinions(), available_evidence_ids={"e1"})
        self.assertEqual(result.status, "INSUFFICIENT_EVIDENCE")
        duplicate_group = self.opinions()
        duplicate_group[1] = ReviewOpinion("reviewer-B", "group-A", "claim-1", "SUPPORT", ("e2",))
        with self.assertRaises(ValueError):
            review_claim(duplicate_group, available_evidence_ids={"e1", "e2"})

    def test_single_reviewer_is_not_independent_review(self):
        result = review_claim(self.opinions()[:1], available_evidence_ids={"e1"})
        self.assertEqual(result.status, "INSUFFICIENT_REVIEW")
        self.assertFalse(result.execution_authorized)


class EvaluationTests(unittest.TestCase):
    def fixtures(self, expected_status="EVIDENCE_AVAILABLE"):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        evidence = {
            "e1": EvidenceRecord("e1", "fixture-source", EvidenceLabel.OBSERVED,
                                "2026-12-11T23:59:30Z", "fixture observation"),
        }
        case = BenchmarkCase(
            "case-1", Hypothesis("h1", "fixture hypothesis", ("e1",)),
            expected_status, ("e1",),
        )
        return now, evidence, case

    def test_benchmark_passes_expected_evidence_coverage(self):
        now, evidence, case = self.fixtures()
        report = run_benchmark("baseline", [case], evidence,
                               as_of=now, max_age_seconds=120)
        self.assertEqual(report.passed_count, 1)
        self.assertEqual(report.failed_count, 0)
        self.assertEqual(report.pass_rate, 1.0)
        self.assertTrue(report.case_results[0].passed)
        self.assertTrue(any("not truth" in item for item in report.limitations))

    def test_benchmark_reports_mismatch_and_regression(self):
        now, evidence, good_case = self.fixtures()
        baseline = run_benchmark("baseline", [good_case], evidence,
                                 as_of=now, max_age_seconds=120)
        _, _, bad_case = self.fixtures("INSUFFICIENT_EVIDENCE")
        candidate = run_benchmark("candidate", [bad_case], evidence,
                                  as_of=now, max_age_seconds=120)
        regression = compare_reports(baseline, candidate)
        self.assertEqual(regression.newly_failed_case_ids, ("case-1",))
        self.assertTrue(regression.comparable)
        self.assertFalse(candidate.case_results[0].passed)

    def test_duplicate_cases_and_invalid_status_rejected(self):
        now, evidence, case = self.fixtures()
        with self.assertRaises(ValueError):
            run_benchmark("suite", [case, case], evidence,
                          as_of=now, max_age_seconds=120)
        invalid = BenchmarkCase("bad", case.hypothesis, "TRUE", ("e1",))
        with self.assertRaises(ValueError):
            run_benchmark("suite", [invalid], evidence,
                          as_of=now, max_age_seconds=120)

    def test_changed_case_set_is_not_comparable(self):
        now, evidence, case = self.fixtures()
        baseline = run_benchmark("baseline", [case], evidence,
                                 as_of=now, max_age_seconds=120)
        candidate = run_benchmark("candidate", [], evidence,
                                  as_of=now, max_age_seconds=120)
        self.assertFalse(compare_reports(baseline, candidate).comparable)


class EpisodicMemoryTests(unittest.TestCase):
    def episode(self, episode_id="ep-1", outcome="SUCCESS", **kwargs):
        from datetime import datetime, timezone
        return MemoryEpisode(
            episode_id, "2026-12-12T00:00:00Z", "EURUSD",
            "analysis completed", outcome, ("e1",),
            ("risk limit breached",) if outcome == "FAILURE" else (),
            ("forex", "reviewed"),
        )

    def test_append_replay_and_snapshot_are_deterministic(self):
        memory = EpisodicMemory()
        first = self.episode()
        memory.append(first, available_evidence_ids={"e1"})
        snapshot = memory.snapshot()
        memory.append(
            MemoryEpisode("ep-2", "2026-12-12T01:00:00Z", "GBPUSD",
                          "wait for confirmation", "WAIT", (), (), ("forex",)),
            available_evidence_ids=set(),
        )
        self.assertEqual(memory.read_snapshot(snapshot), (first,))
        self.assertEqual(memory.replay(topic="EURUSD"), (first,))
        self.assertEqual(memory.replay(tag="forex", limit=1)[0].episode_id, "ep-2")
        self.assertTrue(memory.verify())

    def test_failures_require_reason_and_missing_evidence_is_rejected(self):
        with self.assertRaises(ValueError):
            MemoryEpisode("bad", "2026-12-12T00:00:00Z", "EURUSD",
                          "failed", "FAILURE", ("e1",))
        memory = EpisodicMemory()
        with self.assertRaises(ValueError):
            memory.append(self.episode(), available_evidence_ids=set())
        self.assertEqual(memory.episode_count, 0)

    def test_duplicate_ids_capacity_and_bad_snapshot_fail_closed(self):
        memory = EpisodicMemory(max_episodes=1)
        item = self.episode()
        memory.append(item, available_evidence_ids={"e1"})
        with self.assertRaises(ValueError):
            memory.append(item, available_evidence_ids={"e1"})
        with self.assertRaises(ValueError):
            memory.append(self.episode("ep-2"), available_evidence_ids={"e1"})
        with self.assertRaises(ValueError):
            memory.read_snapshot(MemorySnapshot(1, 1, "0" * 64))
        with self.assertRaises(ValueError):
            memory.replay(limit=2)

    def test_episode_collections_must_be_immutable(self):
        with self.assertRaises(TypeError):
            MemoryEpisode("ep", "2026-12-12T00:00:00Z", "EURUSD",
                          "summary", "SUCCESS", ["e1"], (), ())


class LearningControlTests(unittest.TestCase):
    def make_memory(self):
        memory = EpisodicMemory()
        memory.append(
            MemoryEpisode("failed-1", "2026-12-12T00:00:00Z", "EURUSD",
                          "invalid entry", "FAILURE", ("e1",),
                          ("RISK_LIMIT_BREACH",), ("forex",)),
            available_evidence_ids={"e1"},
        )
        memory.append(
            MemoryEpisode("failed-2", "2026-12-12T01:00:00Z", "GBPUSD",
                          "invalid entry", "FAILURE", ("e2",),
                          ("RISK_LIMIT_BREACH",), ("forex",)),
            available_evidence_ids={"e2"},
        )
        return memory

    def test_exact_error_match_returns_warning_not_causal_claim(self):
        memory = self.make_memory()
        warning = find_repeated_errors(memory, "RISK_LIMIT_BREACH")
        self.assertEqual(warning.occurrence_count, 2)
        self.assertEqual(warning.matching_episode_ids, ("failed-1", "failed-2"))
        self.assertIn("review context", warning.message)
        self.assertEqual(find_repeated_errors(memory, "risk_limit_breach").occurrence_count, 0)

    def test_correction_is_append_only_and_supersession_is_linked(self):
        memory = self.make_memory()
        journal = CorrectionJournal()
        first = LearningCorrection(
            "corr-1", "failed-1", "human-reviewer",
            CauseAssessment.PLAUSIBLE, "Possible stale quote at decision time.", ("e1",),
        )
        journal.append(first, memory=memory, available_evidence_ids={"e1"})
        second = LearningCorrection(
            "corr-2", "failed-1", "human-reviewer",
            CauseAssessment.CONFLICTED, "A second review found contradictory context.",
            ("e1",), "corr-1",
        )
        journal.append(second, memory=memory, available_evidence_ids={"e1"})
        self.assertEqual(journal.history("failed-1"), (first, second))
        self.assertTrue(journal.verify())
        self.assertEqual(memory.replay(outcome="FAILURE")[0].episode_id, "failed-1")

    def test_unknown_evidence_and_unreviewed_episode_rejected(self):
        memory = self.make_memory()
        journal = CorrectionJournal()
        correction = LearningCorrection(
            "corr-1", "failed-1", "reviewer", CauseAssessment.REVIEWED_SUPPORTED,
            "reviewed rationale", ("missing",),
        )
        with self.assertRaises(ValueError):
            journal.append(correction, memory=memory, available_evidence_ids={"e1"})
        unknown_episode = LearningCorrection(
            "corr-2", "missing-episode", "reviewer", CauseAssessment.UNKNOWN,
            "no conclusion", (),
        )
        with self.assertRaises(ValueError):
            journal.append(unknown_episode, memory=memory, available_evidence_ids=set())
        self.assertTrue(journal.verify())

    def test_duplicate_and_invalid_supersession_rejected(self):
        memory = self.make_memory()
        journal = CorrectionJournal()
        first = LearningCorrection(
            "corr-1", "failed-1", "reviewer", CauseAssessment.UNKNOWN, "not known", (),
        )
        journal.append(first, memory=memory, available_evidence_ids=set())
        with self.assertRaises(ValueError):
            journal.append(first, memory=memory, available_evidence_ids=set())
        invalid = LearningCorrection(
            "corr-2", "failed-2", "reviewer", CauseAssessment.PLAUSIBLE,
            "cannot supersede a correction for another episode", (), "corr-1",
        )
        with self.assertRaises(ValueError):
            journal.append(invalid, memory=memory, available_evidence_ids=set())


class PromotionGateTests(unittest.TestCase):
    def reports(self, candidate_expected="EVIDENCE_AVAILABLE"):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        evidence = {
            "e1": EvidenceRecord("e1", "fixture-source", EvidenceLabel.OBSERVED,
                                "2026-12-11T23:59:30Z", "fixture observation"),
        }
        baseline_case = BenchmarkCase(
            "case-1", Hypothesis("h1", "fixture hypothesis", ("e1",)),
            "EVIDENCE_AVAILABLE", ("e1",),
        )
        candidate_case = BenchmarkCase(
            "case-1", Hypothesis("h1", "fixture hypothesis", ("e1",)),
            candidate_expected, ("e1",) if candidate_expected == "EVIDENCE_AVAILABLE" else (),
        )
        baseline = run_benchmark("baseline", [baseline_case], evidence,
                                 as_of=now, max_age_seconds=120)
        candidate = run_benchmark("candidate", [candidate_case], evidence,
                                  as_of=now, max_age_seconds=120)
        return baseline, candidate

    def test_clean_candidate_only_requests_human_review(self):
        baseline, candidate = self.reports()
        gate = PromotionGate()
        result = gate.assess(
            "proposal-1", baseline, candidate, reviewer_id="reviewer",
            required_evidence_ids=("audit-1",), available_evidence_ids={"audit-1"},
        )
        self.assertEqual(result.status, "HUMAN_REVIEW_REQUIRED")
        self.assertFalse(result.promotion_performed)
        self.assertFalse(result.execution_authorized)
        self.assertTrue(gate.verify())

    def test_regression_and_missing_evidence_block_proposal(self):
        baseline, candidate = self.reports("INSUFFICIENT_EVIDENCE")
        gate = PromotionGate()
        result = gate.assess(
            "proposal-1", baseline, candidate, reviewer_id="reviewer",
            required_evidence_ids=("audit-1",), available_evidence_ids=set(),
        )
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("NEW_REGRESSIONS", result.blockers)
        self.assertIn("MISSING_REQUIRED_EVIDENCE", result.blockers)

    def test_empty_or_tampered_benchmark_report_blocked(self):
        from dataclasses import replace
        baseline, candidate = self.reports()
        gate = PromotionGate()
        tampered = replace(candidate, passed_count=0)
        result = gate.assess(
            "proposal-1", baseline, tampered, reviewer_id="reviewer",
            required_evidence_ids=("audit-1",), available_evidence_ids={"audit-1"},
        )
        self.assertIn("INVALID_CANDIDATE_REPORT", result.blockers)
        self.assertEqual(result.status, "BLOCKED")

    def test_duplicate_proposal_and_missing_reviewer_rejected(self):
        baseline, candidate = self.reports()
        gate = PromotionGate()
        with self.assertRaises(ValueError):
            gate.assess(
                "proposal-1", baseline, candidate, reviewer_id="",
                required_evidence_ids=("audit-1",), available_evidence_ids={"audit-1"},
            )
        gate.assess(
            "proposal-1", baseline, candidate, reviewer_id="reviewer",
            required_evidence_ids=("audit-1",), available_evidence_ids={"audit-1"},
        )
        with self.assertRaises(ValueError):
            gate.assess(
                "proposal-1", baseline, candidate, reviewer_id="reviewer",
                required_evidence_ids=("audit-1",), available_evidence_ids={"audit-1"},
            )


class RegistryTests(unittest.TestCase):
    def test_only_allowlisted_capabilities_register(self):
        registry = SpecialistRegistry({"market.read", "research.read"})
        item = registry.register("MGX", {"market.read"})
        self.assertEqual(item.trust_level, "untrusted_proposal")
        with self.assertRaises(ValueError):
            registry.register("rogue", {"money.transfer"})

    def test_duplicate_specialist_rejected(self):
        registry = SpecialistRegistry({"research.read"})
        registry.register("research", {"research.read"})
        with self.assertRaises(ValueError):
            registry.register("research", {"research.read"})


class PlannerTests(unittest.TestCase):
    def test_deterministic_topological_order(self):
        plan = build_plan([
            PlanStep("report", "Write report", ("analyze",)),
            PlanStep("analyze", "Analyze evidence"),
        ])
        self.assertEqual([x.step_id for x in plan.ordered_steps], ["analyze", "report"])

    def test_cycle_and_depth_limit_rejected(self):
        with self.assertRaises(ValueError):
            build_plan([PlanStep("a", "A", ("b",)), PlanStep("b", "B", ("a",))])
        with self.assertRaises(ValueError):
            build_plan([
                PlanStep("a", "A"),
                PlanStep("b", "B", ("a",)),
                PlanStep("c", "C", ("b",)),
            ], max_depth=2)


class ConflictTests(unittest.TestCase):
    def test_disagreement_is_preserved_as_conflicted(self):
        result = detect_conflicts([
            Claim("MGX", "trend", "bullish", ("e1",)),
            Claim("reviewer", "trend", "bearish", ("e2",)),
        ])
        self.assertEqual(result[0]["status"], "CONFLICTED")
        self.assertEqual(len(result[0]["claims"]), 2)

    def test_agreement_is_not_labeled_conflict(self):
        self.assertEqual(detect_conflicts([
            Claim("A", "trend", "bullish"),
            Claim("B", "trend", "BULLISH"),
        ]), ())


if __name__ == "__main__":
    unittest.main()


class RiskComplianceIntegrationTests(unittest.TestCase):
    def opinions(self, risk="APPROVE_FOR_REVIEW", compliance="APPROVE_FOR_REVIEW",
                 risk_evidence=("risk-e1",), compliance_evidence=("compliance-e1",)):
        from asi_core import ControlOpinion
        return (
            ControlOpinion("RISK", "risk-reviewer", "risk-group", risk, risk_evidence),
            ControlOpinion("COMPLIANCE", "compliance-reviewer", "compliance-group",
                           compliance, compliance_evidence),
        )

    def test_two_independent_clear_opinions_only_request_human_review(self):
        from asi_core import evaluate_risk_compliance
        result = evaluate_risk_compliance(
            "proposal-1", self.opinions(),
            available_evidence_ids={"risk-e1", "compliance-e1"},
        )
        self.assertEqual(result.status, "HUMAN_REVIEW_REQUIRED")
        self.assertTrue(result.human_review_required)
        self.assertFalse(result.execution_authorized)

    def test_either_domain_veto_blocks(self):
        from asi_core import evaluate_risk_compliance
        for risk, compliance, expected in (
            ("VETO", "APPROVE_FOR_REVIEW", "RISK_VETO"),
            ("APPROVE_FOR_REVIEW", "VETO", "COMPLIANCE_VETO"),
        ):
            result = evaluate_risk_compliance(
                "proposal-2", self.opinions(risk, compliance),
                available_evidence_ids={"risk-e1", "compliance-e1"},
            )
            self.assertEqual(result.status, "BLOCKED")
            self.assertIn(expected, result.blockers)
            self.assertFalse(result.execution_authorized)

    def test_missing_domain_or_evidence_fails_closed(self):
        from asi_core import ControlOpinion, evaluate_risk_compliance
        incomplete = evaluate_risk_compliance(
            "proposal-3", (self.opinions()[0],),
            available_evidence_ids={"risk-e1"},
        )
        self.assertEqual(incomplete.status, "BLOCKED_MISSING_OR_DUPLICATE_DOMAIN")
        missing = evaluate_risk_compliance(
            "proposal-4", self.opinions(),
            available_evidence_ids={"risk-e1"},
        )
        self.assertEqual(missing.status, "BLOCKED")
        self.assertIn("UNAVAILABLE_EVIDENCE", missing.blockers)
        duplicate_identity = evaluate_risk_compliance(
            "proposal-5",
            (ControlOpinion("RISK", "same", "g1", "APPROVE_FOR_REVIEW", ("risk-e1",)),
             ControlOpinion("COMPLIANCE", "same", "g2", "APPROVE_FOR_REVIEW",
                            ("compliance-e1",))),
            available_evidence_ids={"risk-e1", "compliance-e1"},
        )
        self.assertEqual(duplicate_identity.status, "BLOCKED_NON_INDEPENDENT_REVIEW")

    def test_abstention_and_bad_inputs_block_or_reject(self):
        from asi_core import ControlOpinion, evaluate_risk_compliance
        result = evaluate_risk_compliance(
            "proposal-6", self.opinions("ABSTAIN", "APPROVE_FOR_REVIEW"),
            available_evidence_ids={"risk-e1", "compliance-e1"},
        )
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("ABSTENTION", result.blockers)
        with self.assertRaises(ValueError):
            evaluate_risk_compliance("", (), available_evidence_ids=set())
        with self.assertRaises(TypeError):
            evaluate_risk_compliance("proposal-7", (object(),),
                                      available_evidence_ids=set())


class ProposalAuthenticationTests(unittest.TestCase):
    def setUp(self):
        from asi_core import HMACProposalAuthenticator
        self.auth = HMACProposalAuthenticator({
            "MGX": ("mgx-key-v1", b"m" * 32),
            "RISK": ("risk-key-v1", b"r" * 32),
        })

    def envelope(self, **changes):
        from asi_core import SignedProposalEnvelope
        values = {
            "specialist_id": "MGX", "key_id": "mgx-key-v1",
            "proposal_id": "proposal-100", "nonce": "nonce-100",
            "issued_at": "2026-12-12T08:00:00+00:00",
            "summary": "Read-only proposal", "evidence_ids": ("evidence-1",),
        }
        values.update(changes)
        # sign() provides canonical bytes/MAC; changes to a signed field after
        # construction intentionally simulate tampering.
        return self.auth.sign(**{
            "specialist_id": values["specialist_id"],
            "proposal_id": values["proposal_id"],
            "nonce": values["nonce"], "issued_at": values["issued_at"],
            "summary": values["summary"], "evidence_ids": values["evidence_ids"],
        }) if values == {
            **values, "key_id": "mgx-key-v1"
        } else SignedProposalEnvelope(
            values["specialist_id"], values["key_id"], values["proposal_id"],
            values["nonce"], values["issued_at"], values["summary"],
            values["evidence_ids"], "0" * 64,
        )

    def test_valid_envelope_authenticates_but_never_authorizes_execution(self):
        envelope = self.auth.sign(
            "MGX", "proposal-101", "nonce-101",
            "2026-12-12T08:00:00+00:00", "Analysis only", ("e1",),
        )
        result = self.auth.verify(envelope)
        self.assertTrue(result.accepted)
        self.assertTrue(result.authenticated)
        self.assertFalse(result.execution_authorized)

    def test_tampering_and_wrong_key_identity_are_rejected(self):
        from dataclasses import replace
        envelope = self.auth.sign(
            "MGX", "proposal-102", "nonce-102",
            "2026-12-12T08:00:00+00:00", "Analysis only", ("e1",),
        )
        tampered = replace(envelope, summary="tampered")
        self.assertEqual(self.auth.verify(tampered).reason, "AUTHENTICATION_FAILED")
        wrong_key = replace(envelope, key_id="risk-key-v1")
        self.assertEqual(self.auth.verify(wrong_key).reason, "KEY_ID_MISMATCH")

    def test_replay_nonce_is_rejected(self):
        envelope = self.auth.sign(
            "MGX", "proposal-103", "nonce-103",
            "2026-12-12T08:00:00+00:00", "Analysis only", ("e1",),
        )
        self.assertTrue(self.auth.verify(envelope).accepted)
        self.assertEqual(self.auth.verify(envelope).reason, "REPLAY_DETECTED")

    def test_unknown_identity_and_weak_keys_are_rejected(self):
        with self.assertRaises(ValueError):
            self.auth.sign(
                "UNKNOWN", "proposal-104", "nonce-104",
                "2026-12-12T08:00:00+00:00", "Analysis only", ("e1",),
            )
        from asi_core import HMACProposalAuthenticator
        with self.assertRaises(ValueError):
            HMACProposalAuthenticator({"MGX": ("weak", b"short")})

    def test_duplicate_or_empty_evidence_is_rejected(self):
        with self.assertRaises(ValueError):
            self.auth.sign(
                "MGX", "proposal-105", "nonce-105",
                "2026-12-12T08:00:00+00:00", "Analysis only", (),
            )
        with self.assertRaises(ValueError):
            self.auth.sign(
                "MGX", "proposal-106", "nonce-106",
                "2026-12-12T08:00:00+00:00", "Analysis only", ("e1", "e1"),
            )


class AuthenticatedProposalIntakeTests(unittest.TestCase):
    def setUp(self):
        from asi_core import HMACProposalAuthenticator
        self.auth = HMACProposalAuthenticator({
            "MGX": ("mgx-key-v1", b"m" * 32),
        })
        self.envelope = self.auth.sign(
            "MGX", "claim-1", "intake-nonce-1",
            "2026-12-12T08:00:00+00:00", "Read-only market analysis", ("e1",),
        )

    def test_valid_proposal_binds_configured_group_without_execution_authority(self):
        from asi_core import authenticate_proposal_intake
        result = authenticate_proposal_intake(
            self.envelope, authenticator=self.auth,
            trusted_independence_groups={"MGX": "market-analysis"},
            available_evidence_ids={"e1"},
        )
        self.assertTrue(result.accepted)
        self.assertEqual(result.proposal.specialist_id, "MGX")
        self.assertEqual(result.proposal.independence_group, "market-analysis")
        self.assertEqual(result.proposal.proposal_id, "claim-1")
        self.assertFalse(result.execution_authorized)
        self.assertFalse(result.proposal.execution_authorized)

    def test_unmapped_specialist_and_missing_evidence_fail_closed(self):
        from asi_core import authenticate_proposal_intake
        unmapped = authenticate_proposal_intake(
            self.envelope, authenticator=self.auth,
            trusted_independence_groups={},
            available_evidence_ids={"e1"},
        )
        self.assertFalse(unmapped.accepted)
        self.assertEqual(unmapped.reason, "UNTRUSTED_OR_UNMAPPED_SPECIALIST")
        # A fresh authenticator is required because successful HMAC verification
        # consumes the process-local nonce even when later intake checks fail.
        from asi_core import HMACProposalAuthenticator
        auth = HMACProposalAuthenticator({"MGX": ("mgx-key-v1", b"m" * 32)})
        envelope = auth.sign(
            "MGX", "claim-2", "intake-nonce-2",
            "2026-12-12T08:00:00+00:00", "Read-only market analysis", ("missing",),
        )
        missing = authenticate_proposal_intake(
            envelope, authenticator=auth,
            trusted_independence_groups={"MGX": "market-analysis"},
            available_evidence_ids=set(),
        )
        self.assertFalse(missing.accepted)
        self.assertEqual(missing.reason, "UNAVAILABLE_EVIDENCE")

    def test_replay_is_rejected_at_intake(self):
        from asi_core import authenticate_proposal_intake
        kwargs = {
            "authenticator": self.auth,
            "trusted_independence_groups": {"MGX": "market-analysis"},
            "available_evidence_ids": {"e1"},
        }
        self.assertTrue(authenticate_proposal_intake(self.envelope, **kwargs).accepted)
        replay = authenticate_proposal_intake(self.envelope, **kwargs)
        self.assertFalse(replay.accepted)
        self.assertEqual(replay.reason, "REPLAY_DETECTED")


class AuthenticatedCouncilTests(unittest.TestCase):
    def setUp(self):
        from asi_core import HMACProposalAuthenticator
        self.auth = HMACProposalAuthenticator({
            "MARKET": ("market-v1", b"a" * 32),
            "RISK": ("risk-v1", b"b" * 32),
            "COMPLIANCE": ("compliance-v1", b"c" * 32),
        })

    def make_envelope(self, specialist, nonce, summary="Evidence review"):
        return self.auth.sign(
            specialist, "claim-asi-1", nonce,
            "2026-12-12T10:00:00+00:00", summary, ("evidence-1",),
        )

    def test_authenticated_disagreement_is_preserved_and_never_executes(self):
        from asi_core import TrustedReviewer, review_authenticated_claim
        envelopes = (
            self.make_envelope("MARKET", "market-nonce"),
            self.make_envelope("RISK", "risk-nonce"),
        )
        result = review_authenticated_claim(
            envelopes, authenticator=self.auth,
            trusted_reviewers={
                "MARKET": TrustedReviewer("market-org", "SUPPORT"),
                "RISK": TrustedReviewer("risk-org", "CHALLENGE"),
            },
            available_evidence_ids={"evidence-1"},
        )
        self.assertTrue(result.accepted)
        self.assertEqual(result.result.status, "CONFLICTED")
        self.assertEqual(set(result.result.reviewers), {"MARKET", "RISK"})
        self.assertFalse(result.execution_authorized)
        self.assertFalse(result.result.execution_authorized)

    def test_untrusted_or_replayed_reviewer_rejects_whole_council(self):
        from asi_core import TrustedReviewer, review_authenticated_claim
        envelope = self.make_envelope("MARKET", "market-replay")
        kwargs = {
            "authenticator": self.auth,
            "trusted_reviewers": {"MARKET": TrustedReviewer("market-org", "SUPPORT")},
            "available_evidence_ids": {"evidence-1"},
        }
        first = review_authenticated_claim((envelope,), **kwargs)
        self.assertTrue(first.accepted)
        self.assertEqual(first.result.status, "INSUFFICIENT_REVIEW")
        replay = review_authenticated_claim((envelope,), **kwargs)
        self.assertFalse(replay.accepted)
        self.assertEqual(replay.reason, "AUTHENTICATION_OR_TRUST_CONFIGURATION_FAILED")

    def test_same_independence_group_and_missing_evidence_fail_closed(self):
        from asi_core import TrustedReviewer, review_authenticated_claim
        envelopes = (
            self.make_envelope("MARKET", "market-same-group"),
            self.make_envelope("RISK", "risk-same-group"),
        )
        result = review_authenticated_claim(
            envelopes, authenticator=self.auth,
            trusted_reviewers={
                "MARKET": TrustedReviewer("shared-group", "SUPPORT"),
                "RISK": TrustedReviewer("shared-group", "CHALLENGE"),
            },
            available_evidence_ids={"evidence-1"},
        )
        self.assertFalse(result.accepted)
        self.assertIn("COUNCIL_INPUT_REJECTED", result.reason)
        fresh = type(self.auth)({
            "MARKET": ("market-v1", b"a" * 32),
            "RISK": ("risk-v1", b"b" * 32),
        })
        missing_envelopes = (
            fresh.sign("MARKET", "claim-asi-1", "m2", "2026-12-12T10:00:00+00:00", "Review", ("missing",)),
            fresh.sign("RISK", "claim-asi-1", "r2", "2026-12-12T10:00:00+00:00", "Review", ("missing",)),
        )
        missing = review_authenticated_claim(
            missing_envelopes, authenticator=fresh,
            trusted_reviewers={
                "MARKET": TrustedReviewer("market-group", "SUPPORT"),
                "RISK": TrustedReviewer("risk-group", "CHALLENGE"),
            },
            available_evidence_ids=set(),
        )
        self.assertFalse(missing.accepted)


class DurableReplayStoreTests(unittest.TestCase):
    def test_nonce_replay_is_rejected_after_store_reopen(self):
        import tempfile
        from pathlib import Path
        from asi_core import HMACProposalAuthenticator, SQLiteNonceStore

        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "asi-replay.sqlite3")
            first_store = SQLiteNonceStore(database)
            first_auth = HMACProposalAuthenticator(
                {"MGX": ("mgx-key-1", b"m" * 32)}, nonce_store=first_store,
            )
            envelope = first_auth.sign(
                "MGX", "claim-1", "nonce-persist-1",
                "2026-12-12T10:00:00+00:00", "Read-only proposal", ("ev-1",),
            )
            self.assertTrue(first_auth.verify(envelope).accepted)
            first_store.close()

            reopened_store = SQLiteNonceStore(database)
            second_auth = HMACProposalAuthenticator(
                {"MGX": ("mgx-key-1", b"m" * 32)}, nonce_store=reopened_store,
            )
            replay = second_auth.verify(envelope)
            self.assertFalse(replay.accepted)
            self.assertEqual(replay.reason, "REPLAY_DETECTED")
            reopened_store.close()

    def test_nonce_reservation_is_atomic_and_storage_failure_fails_closed(self):
        import tempfile
        from pathlib import Path
        from concurrent.futures import ThreadPoolExecutor
        from asi_core import HMACProposalAuthenticator, SQLiteNonceStore

        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteNonceStore(str(Path(directory) / "atomic.sqlite3"))
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(
                    lambda _: store.reserve("MGX", "key-1", "same-nonce"),
                    range(16),
                ))
            self.assertEqual(sum(results), 1)
            auth = HMACProposalAuthenticator(
                {"MGX": ("key-1", b"k" * 32)}, nonce_store=store,
            )
            envelope = auth.sign(
                "MGX", "claim-2", "nonce-store-failure",
                "2026-12-12T10:00:00+00:00", "Proposal", ("ev-2",),
            )
            store.close()
            result = auth.verify(envelope)
            self.assertFalse(result.accepted)
            self.assertEqual(result.reason, "REPLAY_STORE_UNAVAILABLE")


class Ed25519ProposalAuthenticationTests(unittest.TestCase):
    def test_public_key_signature_verifies_and_tampering_fails(self):
        from dataclasses import replace
        from asi_core import Ed25519ProposalSigner, Ed25519ProposalAuthenticator
        signer, public = Ed25519ProposalSigner.generate("MGX", "mgx-ed25519-v1")
        verifier = Ed25519ProposalAuthenticator({("MGX", "mgx-ed25519-v1"): public})
        envelope = signer.sign("claim-ed-1", "ed-nonce-1",
                               "2026-12-12T10:00:00+00:00", "Read-only proposal", ("ev-1",))
        result = verifier.verify(envelope)
        self.assertTrue(result.accepted)
        self.assertEqual(result.reason, "AUTHENTICATED_ED25519")
        self.assertFalse(result.execution_authorized)
        tampered = replace(envelope, summary="tampered proposal")
        rejected = verifier.verify(tampered)
        self.assertFalse(rejected.accepted)
        self.assertEqual(rejected.reason, "SIGNATURE_VERIFICATION_FAILED")

    def test_unknown_key_wrong_signer_and_replay_are_rejected(self):
        from asi_core import Ed25519ProposalSigner, Ed25519ProposalAuthenticator
        signer, public = Ed25519ProposalSigner.generate("MGX", "mgx-v1")
        verifier = Ed25519ProposalAuthenticator({("MGX", "mgx-v1"): public})
        envelope = signer.sign("claim-ed-2", "ed-nonce-2",
                               "2026-12-12T10:00:00+00:00", "Review", ("ev-2",))
        self.assertTrue(verifier.verify(envelope).accepted)
        self.assertEqual(verifier.verify(envelope).reason, "REPLAY_DETECTED")
        unknown = Ed25519ProposalAuthenticator({("OTHER", "other-v1"): public})
        fresh = signer.sign("claim-ed-3", "ed-nonce-3",
                            "2026-12-12T10:00:00+00:00", "Review", ("ev-3",))
        self.assertEqual(unknown.verify(fresh).reason, "UNKNOWN_OR_REVOKED_KEY")

    def test_ed25519_verification_uses_durable_nonce_store(self):
        import tempfile
        from pathlib import Path
        from asi_core import Ed25519ProposalSigner, Ed25519ProposalAuthenticator, SQLiteNonceStore
        signer, public = Ed25519ProposalSigner.generate("RISK", "risk-ed-v1")
        envelope = signer.sign("claim-ed-4", "ed-nonce-persist",
                               "2026-12-12T10:00:00+00:00", "Risk review", ("ev-4",))
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "ed25519-replay.sqlite3")
            store1 = SQLiteNonceStore(database)
            verifier1 = Ed25519ProposalAuthenticator(
                {("RISK", "risk-ed-v1"): public}, nonce_store=store1,
            )
            self.assertTrue(verifier1.verify(envelope).accepted)
            store1.close()
            store2 = SQLiteNonceStore(database)
            verifier2 = Ed25519ProposalAuthenticator(
                {("RISK", "risk-ed-v1"): public}, nonce_store=store2,
            )
            self.assertEqual(verifier2.verify(envelope).reason, "REPLAY_DETECTED")
            store2.close()


class Ed25519AuthenticatedCouncilTests(unittest.TestCase):
    def test_ed25519_council_authenticates_reviewers_and_preserves_conflict(self):
        from asi_core import (
            Ed25519ProposalSigner, Ed25519ProposalAuthenticator,
            Ed25519TrustedReviewer, review_ed25519_claim,
        )
        market_signer, market_public = Ed25519ProposalSigner.generate("MARKET", "market-v1")
        risk_signer, risk_public = Ed25519ProposalSigner.generate("RISK", "risk-v1")
        verifier = Ed25519ProposalAuthenticator({
            ("MARKET", "market-v1"): market_public,
            ("RISK", "risk-v1"): risk_public,
        })
        market = market_signer.sign("claim-council-ed", "market-1",
            "2026-12-12T10:00:00+00:00", "Evidence supports claim", ("ev-1",))
        risk = risk_signer.sign("claim-council-ed", "risk-1",
            "2026-12-12T10:00:00+00:00", "Evidence challenges claim", ("ev-1",))
        result = review_ed25519_claim(
            (market, risk), authenticator=verifier,
            trusted_reviewers={
                "MARKET": Ed25519TrustedReviewer("market-team", "SUPPORT"),
                "RISK": Ed25519TrustedReviewer("risk-team", "CHALLENGE"),
            },
            available_evidence_ids={"ev-1"},
        )
        self.assertTrue(result.accepted)
        self.assertEqual(result.result.status, "CONFLICTED")
        self.assertFalse(result.execution_authorized)
        self.assertFalse(result.result.execution_authorized)

    def test_ed25519_council_rejects_bad_key_group_and_missing_evidence(self):
        from dataclasses import replace
        from asi_core import (
            Ed25519ProposalSigner, Ed25519ProposalAuthenticator,
            Ed25519TrustedReviewer, review_ed25519_claim,
        )
        signer_a, pub_a = Ed25519ProposalSigner.generate("A", "a-v1")
        signer_b, pub_b = Ed25519ProposalSigner.generate("B", "b-v1")
        verifier = Ed25519ProposalAuthenticator({("A", "a-v1"): pub_a, ("B", "b-v1"): pub_b})
        a = signer_a.sign("claim-ed-check", "a-nonce",
            "2026-12-12T10:00:00+00:00", "Proposal A", ("missing",))
        b = signer_b.sign("claim-ed-check", "b-nonce",
            "2026-12-12T10:00:00+00:00", "Proposal B", ("missing",))
        trusted = {
            "A": Ed25519TrustedReviewer("group-a", "SUPPORT"),
            "B": Ed25519TrustedReviewer("group-b", "CHALLENGE"),
        }
        missing = review_ed25519_claim(
            (a, b), authenticator=verifier, trusted_reviewers=trusted,
            available_evidence_ids=set(),
        )
        self.assertFalse(missing.accepted)
        self.assertEqual(missing.reason, "AUTHENTICATION_OR_TRUST_CONFIGURATION_FAILED")

        signer_c, pub_c = Ed25519ProposalSigner.generate("C", "c-v1")
        c = signer_c.sign("claim-ed-check", "c-nonce",
            "2026-12-12T10:00:00+00:00", "Proposal C", ("ev-1",))
        verifier2 = Ed25519ProposalAuthenticator({
            ("A", "a-v1"): pub_a, ("C", "c-v1"): pub_c,
        })
        aa = signer_a.sign("claim-ed-check", "a-new",
            "2026-12-12T10:00:00+00:00", "Proposal A", ("ev-1",))
        cc = c
        same_group = review_ed25519_claim(
            (aa, cc), authenticator=verifier2,
            trusted_reviewers={
                "A": Ed25519TrustedReviewer("same", "SUPPORT"),
                "C": Ed25519TrustedReviewer("same", "CHALLENGE"),
            },
            available_evidence_ids={"ev-1"},
        )
        self.assertFalse(same_group.accepted)
        self.assertIn("COUNCIL_INPUT_REJECTED", same_group.reason)


class Ed25519KeyLifecycleTests(unittest.TestCase):
    def test_revoked_and_expired_keys_fail_closed(self):
        from datetime import datetime, timezone
        from asi_core import (
            Ed25519ProposalSigner, Ed25519ProposalAuthenticator,
            Ed25519TrustedKey,
        )
        signer, public = Ed25519ProposalSigner.generate("OPS", "ops-v2")
        envelope = signer.sign("key-lifecycle-1", "key-nonce-1",
            "2026-12-12T10:00:00+00:00", "Key lifecycle check", ("ev-key",))
        now = lambda: datetime(2026, 12, 12, 11, 0, tzinfo=timezone.utc)
        revoked = Ed25519ProposalAuthenticator({
            ("OPS", "ops-v2"): Ed25519TrustedKey(
                public, "2026-01-01T00:00:00+00:00",
                "2027-01-01T00:00:00+00:00", True,
            ),
        }, clock=now)
        self.assertEqual(revoked.verify(envelope).reason, "KEY_REVOKED")
        expired = Ed25519ProposalAuthenticator({
            ("OPS", "ops-v2"): Ed25519TrustedKey(
                public, "2025-01-01T00:00:00+00:00",
                "2026-12-01T00:00:00+00:00", False,
            ),
        }, clock=now)
        self.assertEqual(expired.verify(envelope).reason, "SIGNATURE_OUTSIDE_KEY_VALIDITY")

    def test_validity_window_is_enforced_at_verification_time(self):
        from datetime import datetime, timezone
        from asi_core import (
            Ed25519ProposalSigner, Ed25519ProposalAuthenticator,
            Ed25519TrustedKey,
        )
        signer, public = Ed25519ProposalSigner.generate("OPS2", "ops2-v1")
        envelope = signer.sign("key-lifecycle-2", "key-nonce-2",
            "2026-12-12T10:00:00+00:00", "Valid interval", ("ev-key2",))
        key = Ed25519TrustedKey(
            public, "2026-12-01T00:00:00+00:00",
            "2026-12-31T23:59:59+00:00", False,
        )
        inside = Ed25519ProposalAuthenticator(
            {("OPS2", "ops2-v1"): key},
            clock=lambda: datetime(2026, 12, 12, 11, 0, tzinfo=timezone.utc),
        )
        self.assertTrue(inside.verify(envelope).accepted)
        outside = Ed25519ProposalAuthenticator(
            {("OPS2", "ops2-v1"): key},
            clock=lambda: datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(outside.verify(envelope).reason, "KEY_NOT_CURRENTLY_VALID")


class MGXToASICouncilPipelineTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timezone
        from asi_core import (
            ASIMGXGateway, Ed25519ProposalSigner, Ed25519ProposalAuthenticator,
            MGXAnalysisPacket, MGXEvidence, MGXReadOnlyAdapter,
            EvidenceLabel, SpecialistRegistry, SpecialistGrant,
            SpecialistAccessBoundary, MGXReviewPipelineResult,
        )
        self.now = lambda: datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        registry = SpecialistRegistry({"evidence:read", "analysis:propose"})
        registry.register("MGX", {"evidence:read", "analysis:propose"})
        grant = SpecialistGrant(
            "MGX", frozenset({"evidence:read", "analysis:propose"}),
            frozenset({"market:forex:EURUSD"}), frozenset({"quote-1"}),
        )
        self.adapter = MGXReadOnlyAdapter(
            SpecialistAccessBoundary(registry, (grant,)), clock=self.now,
        )
        self.packet = MGXAnalysisPacket(
            "asi-pipeline-001", "FOREX", "EURUSD",
            "2026-12-12T08:00:00+00:00", "MGX-offline-export",
            "WAIT: insufficient confirmation", "medium", "WAIT",
            (MGXEvidence(
                "quote-1", "fixture-feed", EvidenceLabel.OBSERVED,
                "2026-12-12T07:59:30+00:00", "fixture evidence only",
            ),),
        )
        self.mgx_signer, mgx_public = Ed25519ProposalSigner.generate("MGX", "mgx-pipeline-v1")
        self.mgx_auth = Ed25519ProposalAuthenticator(
            {("MGX", "mgx-pipeline-v1"): mgx_public}, clock=self.now,
        )
        self.mgx_envelope = self.mgx_signer.sign(
            self.packet.packet_id, "mgx-pipeline-nonce",
            self.packet.observed_at, self.adapter.signing_manifest(self.packet),
            ("quote-1",),
        )
        self.asi_signer, _ = Ed25519ProposalSigner.generate("ASI_CORE", "asi-pipeline-receipt")
        self.gateway = ASIMGXGateway(
            self.adapter, mgx_authenticator=self.mgx_auth,
            asi_signer=self.asi_signer, clock=self.now,
        )
        self.review_signer_a, pub_a = Ed25519ProposalSigner.generate("ASI_TECH", "tech-v1")
        self.review_signer_b, pub_b = Ed25519ProposalSigner.generate("ASI_RISK", "risk-v1")
        self.review_auth = Ed25519ProposalAuthenticator(
            {("ASI_TECH", "tech-v1"): pub_a, ("ASI_RISK", "risk-v1"): pub_b},
            clock=self.now,
        )
        self.trusted = {
            "ASI_TECH": __import__("asi_core").Ed25519TrustedReviewer("technical-review", "SUPPORT"),
            "ASI_RISK": __import__("asi_core").Ed25519TrustedReviewer("risk-review", "CHALLENGE"),
        }

    def reviewer_envelopes(self, evidence_ids=("quote-1",)):
        issued = "2026-12-12T08:00:00+00:00"
        return (
            self.review_signer_a.sign(
                self.packet.packet_id, "tech-review-nonce", issued,
                "Technical review: retain WAIT pending confirmation", tuple(evidence_ids),
            ),
            self.review_signer_b.sign(
                self.packet.packet_id, "risk-review-nonce", issued,
                "Risk review: challenge due to insufficient independent data", tuple(evidence_ids),
            ),
        )

    def test_signed_mgx_packet_reaches_council_and_preserves_conflict(self):
        from asi_core import review_mgx_packet
        result = review_mgx_packet(
            self.packet, self.mgx_envelope, self.reviewer_envelopes(),
            gateway=self.gateway, reviewer_authenticator=self.review_auth,
            trusted_reviewers=self.trusted,
        )
        self.assertTrue(result.accepted)
        self.assertEqual(result.council_intake.result.status, "CONFLICTED")
        self.assertEqual(result.gateway_response.status, "RECEIVED_FOR_REVIEW")
        self.assertEqual(result.gateway_response.decision_state, "NOT_EVALUATED")
        self.assertFalse(result.execution_authorized)
        self.assertFalse(result.council_intake.execution_authorized)
        self.assertFalse(result.council_intake.result.execution_authorized)

    def test_council_cannot_cite_evidence_outside_authenticated_mgx_packet(self):
        from asi_core import review_mgx_packet
        result = review_mgx_packet(
            self.packet, self.mgx_envelope,
            self.reviewer_envelopes(("invented-evidence",)),
            gateway=self.gateway, reviewer_authenticator=self.review_auth,
            trusted_reviewers=self.trusted,
        )
        self.assertFalse(result.accepted)
        self.assertTrue(result.reason.startswith("ASI_COUNCIL_INTAKE_REJECTED"))
        self.assertFalse(result.execution_authorized)

    def test_mgx_cannot_count_itself_as_an_asi_independent_reviewer(self):
        from asi_core import review_mgx_packet
        mgx_as_reviewer = self.mgx_signer.sign(
            self.packet.packet_id, "mgx-reviewer-forbidden",
            self.packet.observed_at, "MGX cannot review itself", ("quote-1",),
        )
        result = review_mgx_packet(
            self.packet, self.mgx_envelope, (mgx_as_reviewer,),
            gateway=self.gateway, reviewer_authenticator=self.review_auth,
            trusted_reviewers=self.trusted,
        )
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "INVALID_OR_NON_INDEPENDENT_REVIEWER_ENVELOPE")
        self.assertFalse(result.execution_authorized)

    def test_untrusted_or_invalid_reviewer_fails_closed(self):
        from asi_core import review_mgx_packet
        envelopes = self.reviewer_envelopes()
        result = review_mgx_packet(
            self.packet, self.mgx_envelope, envelopes,
            gateway=self.gateway, reviewer_authenticator=self.review_auth,
            trusted_reviewers={"ASI_TECH": self.trusted["ASI_TECH"]},
        )
        self.assertFalse(result.accepted)
        self.assertFalse(result.execution_authorized)



class DurableCouncilJournalTests(MGXToASICouncilPipelineTests):
    def setUp(self):
        super().setUp()
        import tempfile
        from pathlib import Path
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / "council.sqlite3")
        from asi_core import CouncilResult, SQLiteCouncilJournal
        self.journal = SQLiteCouncilJournal(self.path)
        self.result = CouncilResult(
            "packet-journal-1", "CONFLICTED", ("ASI_RISK", "ASI_TECH"),
            ("quote-1",), (), ("Reviewers disagree.",), False,
        )

    def tearDown(self):
        self.journal.close()
        self.temp.cleanup()

    def test_append_survives_restart_and_verifies(self):
        first = self.journal.append(
            "packet-journal-1", self.result,
            recorded_at="2026-12-12T10:00:00+00:00",
        )
        self.assertEqual(first.sequence, 1)
        self.assertTrue(self.journal.verify())
        self.journal.close()
        from asi_core import SQLiteCouncilJournal
        self.journal = SQLiteCouncilJournal(self.path)
        restored = self.journal.get("packet-journal-1", "packet-journal-1")
        self.assertEqual(restored, first)
        self.assertTrue(self.journal.verify())

    def test_duplicate_packet_claim_is_rejected(self):
        self.journal.append("packet-journal-1", self.result,
                            recorded_at="2026-12-12T10:00:00+00:00")
        with self.assertRaises(Exception):
            self.journal.append("packet-journal-1", self.result,
                                recorded_at="2026-12-12T10:01:00+00:00")
        self.assertEqual(len(self.journal.records()), 1)
        self.assertTrue(self.journal.verify())

    def test_hash_chain_detects_payload_tampering(self):
        self.journal.append("packet-journal-1", self.result,
                            recorded_at="2026-12-12T10:00:00+00:00")
        self.journal._connection.execute(
            "DROP TRIGGER asi_council_events_no_update"
        )
        self.journal._connection.execute(
            "UPDATE asi_council_events SET payload_json='{}' WHERE sequence=1"
        )
        self.assertFalse(self.journal.verify())

    def test_tampered_journal_refuses_new_appends(self):
        self.journal.append("packet-journal-1", self.result,
                            recorded_at="2026-12-12T10:00:00+00:00")
        self.journal._connection.execute(
            "DROP TRIGGER asi_council_events_no_update"
        )
        self.journal._connection.execute(
            "UPDATE asi_council_events SET payload_json='{}' WHERE sequence=1"
        )
        with self.assertRaises(Exception):
            self.journal.append(
                "packet-journal-2", self.result,
                recorded_at="2026-12-12T10:01:00+00:00",
            )
        count = self.journal._connection.execute(
            "SELECT COUNT(*) FROM asi_council_events"
        ).fetchone()[0]
        self.assertEqual(count, 1)
        self.assertFalse(self.journal.verify())
        with self.assertRaises(Exception):
            self.journal.records()
        with self.assertRaises(Exception):
            self.journal.get("packet-journal-1", "packet-journal-1")

    def test_append_only_trigger_blocks_update_and_delete(self):
        self.journal.append("packet-journal-1", self.result,
                            recorded_at="2026-12-12T10:00:00+00:00")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.journal._connection.execute(
                "UPDATE asi_council_events SET payload_json='{}' WHERE sequence=1"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.journal._connection.execute(
                "DELETE FROM asi_council_events WHERE sequence=1"
            )

    def test_invalid_time_and_execution_authority_are_rejected(self):
        from asi_core import CouncilResult
        with self.assertRaises(ValueError):
            self.journal.append("p2", self.result, recorded_at="2026-12-12T10:00:00")
        unsafe = CouncilResult(
            "p3", "APPROVED", ("a", "b"), ("quote-1",), (), (), True,
        )
        with self.assertRaises(ValueError):
            self.journal.append("p3", unsafe,
                                recorded_at="2026-12-12T10:00:00+00:00")

    def test_pipeline_fails_closed_when_journal_write_fails(self):
        from unittest.mock import patch
        from asi_core import review_mgx_packet
        with patch.object(self.journal, "append", side_effect=OSError("disk full")):
            result = review_mgx_packet(
                self.packet, self.mgx_envelope, self.reviewer_envelopes(),
                gateway=self.gateway, reviewer_authenticator=self.review_auth,
                trusted_reviewers=self.trusted, journal=self.journal,
            )
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "COUNCIL_JOURNAL_WRITE_FAILED")
        self.assertFalse(result.execution_authorized)

    def test_pipeline_persists_exact_council_result(self):
        from asi_core import review_mgx_packet
        result = review_mgx_packet(
            self.packet, self.mgx_envelope, self.reviewer_envelopes(),
            gateway=self.gateway, reviewer_authenticator=self.review_auth,
            trusted_reviewers=self.trusted, journal=self.journal,
        )
        self.assertTrue(result.accepted)
        self.assertIsNotNone(result.journal_record)
        self.assertEqual(result.journal_record.packet_id, self.packet.packet_id)
        self.assertEqual(result.journal_record.status, "CONFLICTED")
        self.assertFalse(result.execution_authorized)
        self.assertTrue(self.journal.verify())


    def test_concurrent_duplicate_append_has_exactly_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        from asi_core import SQLiteCouncilJournal
        journals = [SQLiteCouncilJournal(self.path) for _ in range(8)]
        try:
            def attempt(journal):
                try:
                    journal.append(
                        "packet-race", self.result,
                        recorded_at="2026-12-12T10:00:00+00:00",
                    )
                    return True
                except Exception:
                    return False
            with ThreadPoolExecutor(max_workers=8) as pool:
                outcomes = list(pool.map(attempt, journals))
            self.assertEqual(sum(outcomes), 1)
            self.assertTrue(self.journal.verify())
            self.assertEqual(len(self.journal.records()), 1)
        finally:
            for journal in journals:
                journal.close()


    def test_pipeline_without_journal_is_explicitly_non_durable(self):
        from asi_core import review_mgx_packet
        result = review_mgx_packet(
            self.packet, self.mgx_envelope, self.reviewer_envelopes(),
            gateway=self.gateway, reviewer_authenticator=self.review_auth,
            trusted_reviewers=self.trusted,
        )
        self.assertTrue(result.accepted)
        self.assertFalse(result.durable)
        self.assertIsNone(result.journal_record)
        self.assertTrue(result.reason.startswith("ASI_COUNCIL_REVIEW_COMPLETED_NOT_PERSISTED"))
        self.assertFalse(result.execution_authorized)
