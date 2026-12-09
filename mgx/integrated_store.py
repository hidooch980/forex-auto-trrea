    def rank_and_persist_research_opportunities(
        self, opportunities, *, contexts_by_opportunity, dq_evidence_by_opportunity, now_utc: str,
        trigger_confirmations, actor_ref: str, event_id: str,
        idempotency_key: str, account_guard_event_id: str | None = None,
        **rank_options,
    ) -> PersistedResearchRankingResult:
        """Rank from store-owned source health and append one replayable audit event.

        Source contracts, revisions and health are read from one verified
        point-in-time registry snapshot. Caller-supplied health overrides are
        forbidden. The journal stores the exact opportunity/context manifest
        and ranking output in one idempotent analysis_run event. Attribution is
        not authenticated identity and the result never grants execution.
        """
        from mgx.gfimac import GFIMACError, SourceStatus
        from mgx.mieds import Evidence, Opportunity, OpportunityScanItem, OpportunityScanReport
        from mgx.dq_decision_gate import (
            DQEvidenceContext, evaluate_opportunity_dq_evidence,
        )
        from mgx.research_opportunity_ranker import (
            ResearchRankingContext, rank_research_opportunities,
        )

        forbidden = {"source_health_state_by_id", "require_source_health", "surveillance_state_by_opportunity"}
        if forbidden.intersection(rank_options):
            raise IntegratedStoreError("research_ranking_source_health_and_surveillance_are_store_managed")
        rows = tuple(opportunities)
        if any(not isinstance(item, Opportunity) for item in rows):
            raise IntegratedStoreError("research_ranking_opportunities_must_be_typed")
        if not isinstance(contexts_by_opportunity, dict):
            from collections.abc import Mapping
            if not isinstance(contexts_by_opportunity, Mapping):
                raise IntegratedStoreError("research_ranking_contexts_must_be_mapping")
        opportunity_ids = [item.opportunity_id for item in rows]
        if len(set(opportunity_ids)) != len(opportunity_ids):
            raise IntegratedStoreError("research_ranking_opportunity_ids_must_be_unique")
        extra_contexts = set(contexts_by_opportunity).difference(opportunity_ids)
        if extra_contexts:
            raise IntegratedStoreError("research_ranking_context_manifest_mismatch")
        from collections.abc import Mapping
        if not isinstance(dq_evidence_by_opportunity, Mapping):
            raise IntegratedStoreError("dq_evidence_contexts_must_be_mapping")
        missing_dq = set(opportunity_ids).difference(dq_evidence_by_opportunity)
        extra_dq = set(dq_evidence_by_opportunity).difference(opportunity_ids)
        if missing_dq or extra_dq:
            raise IntegratedStoreError("dq_evidence_context_manifest_mismatch")
        if not isinstance(trigger_confirmations, Mapping):
            raise IntegratedStoreError("research_ranking_trigger_confirmations_must_be_mapping")
        for opportunity_id, context in contexts_by_opportunity.items():
            if not isinstance(context, ResearchRankingContext):
                raise IntegratedStoreError(
                    "research_ranking_context_invalid:" + str(opportunity_id)
                )

        if not self.verify():
            raise IntegratedStoreError("integrated_journal_integrity_failed")
        registry, health, revisions = self.gfimac_snapshot_details(as_of_utc=now_utc)

        used_source_ids = set()
        for opportunity in rows:
            for evidence in (
                tuple(opportunity.supporting_evidence)
                + tuple(opportunity.contradictory_evidence)
            ):
                if not isinstance(evidence, Evidence):
                    raise IntegratedStoreError("research_ranking_evidence_must_be_typed")
                used_source_ids.update(evidence.source_ids)

        # A registered source must be reviewed and cover the exact instrument.
        # This is still registry metadata and caller-reported health, not a live
        # network probe or proof that a broker/provider is currently connected.
        source_health = dict(health)
        for source_id in sorted(used_source_ids):
            try:
                source = registry.get(source_id)
            except GFIMACError:
                source_health[source_id] = "SOURCE_NOT_REGISTERED"
                continue
            if source.status is not SourceStatus.REVIEWED:
                source_health[source_id] = "SOURCE_NOT_REVIEWED"
                continue
            scoped_instruments = {
                opportunity.instrument_id
                for opportunity in rows
                if any(
                    source_id in evidence.source_ids
                    for evidence in (
                        tuple(opportunity.supporting_evidence)
                        + tuple(opportunity.contradictory_evidence)
                    )
                )
            }
            if not scoped_instruments.issubset(set(source.coverage)):
                source_health[source_id] = "SOURCE_SCOPE_MISMATCH"

        dq_eligible = []
        dq_waiting = []
        dq_no_trade = []
        dq_statuses = {}
        dq_evidence_inputs = {}
        material_conflicts = set(rank_options.get("material_conflicts", ()))
        for opportunity in rows:
            oid = opportunity.opportunity_id
            context = dq_evidence_by_opportunity[oid]
            if not isinstance(context, DQEvidenceContext):
                raise IntegratedStoreError("dq_evidence_context_invalid:" + str(oid))
            dq_evidence_inputs[oid] = {
                "coverage_manifest": asdict(context.coverage_manifest),
                "calendar_snapshot": asdict(context.calendar_snapshot),
                "calendar_import": asdict(context.calendar),
                "instrument_registry_snapshot": [
                    asdict(item) for item in context.instrument_registry.snapshot()
                ],
                "instrument_registry_snapshot_hash": context.instrument_registry.snapshot_hash,
                "currency_registry_version": context.currency_registry.version,
                "currency_registry_entries": [
                    asdict(item) for item in sorted(
                        context.currency_registry._entries.values(),
                        key=lambda item: item.code,
                    )
                ],
                "venue_id": context.venue_id,
                "market_scope": context.market_scope,
                "exact_broker_symbol": context.exact_broker_symbol,
            }
            try:
                gate = evaluate_opportunity_dq_evidence(
                    opportunity, context, as_of_utc=now_utc,
                    trigger_confirmed=trigger_confirmations.get(oid, False),
                    material_conflict=oid in material_conflicts,
                )
            except (ValueError, TypeError) as exc:
                dq_statuses[oid] = {
                    "dq03": "COVERAGE_UNKNOWN",
                    "dq04": "CALENDAR_COMPLETENESS_UNKNOWN",
                    "dq06": "INSTRUMENT_MAPPING_UNKNOWN",
                    "reason": "dq_evidence_invalid:" + str(exc),
                }
                dq_waiting.append(OpportunityScanItem(
                    oid, "WAIT", dq_statuses[oid]["reason"], opportunity.score.score,
                ))
                continue
            dq_statuses[oid] = {
                "dq03": gate.dq03_status,
                "dq04": gate.dq04_status,
                "dq06": gate.dq06_status,
                "reasons": list(gate.reasons),
                "coverage_manifest_id": context.coverage_manifest.manifest_id,
                "calendar_snapshot_id": context.calendar_snapshot.snapshot_id,
                "calendar_raw_sha256": context.calendar_snapshot.raw_sha256,
                "venue_id": context.venue_id,
                "market_scope": context.market_scope,
                "exact_broker_symbol": context.exact_broker_symbol,
                "currency_registry_version": context.currency_registry.version,
            }
            if gate.dq03_status == "NOT_COVERED":
                dq_no_trade.append(OpportunityScanItem(
                    oid, "NO_TRADE", ";".join(gate.reasons) or "market_coverage_closed",
                    opportunity.score.score,
                ))
            elif (
                gate.dq03_status == "COVERED"
                and gate.dq04_status == "MANUALLY_MATCHED_TO_PUBLISHER"
                and gate.dq06_status == "INSTRUMENT_MAPPING_REVIEWED"
            ):
                dq_eligible.append(opportunity)
            else:
                dq_waiting.append(OpportunityScanItem(
                    oid, "WAIT", ";".join(gate.reasons) or "dq_evidence_not_accepted",
                    opportunity.score.score,
                ))

        eligible_ids = {item.opportunity_id for item in dq_eligible}
        report = rank_research_opportunities(
            dq_eligible,
            contexts_by_opportunity={
                key: value for key, value in contexts_by_opportunity.items()
                if key in eligible_ids
            },
            now_utc=now_utc,
            trigger_confirmations={
                key: value for key, value in trigger_confirmations.items()
                if key in eligible_ids
            },
            source_health_state_by_id=source_health,
            surveillance_state_by_opportunity={},
            **rank_options,
        )
        combined_scan = OpportunityScanReport(
            best_opportunities=report.scan.best_opportunities,
            high_quality_setups=report.scan.high_quality_setups,
            developing_setups=report.scan.developing_setups,
            waiting_for_confirmation=tuple(sorted(
                report.scan.waiting_for_confirmation + tuple(dq_waiting),
                key=lambda item: item.opportunity_id,
            )),
            rejected_opportunities=report.scan.rejected_opportunities,
            no_trade_candidates=tuple(sorted(
                report.scan.no_trade_candidates + tuple(dq_no_trade),
                key=lambda item: item.opportunity_id,
            )),
        )
        report = replace(
            report,
            scan=combined_scan,
            received_count=len(rows),
            pre_gate_wait_count=report.pre_gate_wait_count + len(dq_waiting),
        )
        if report.human_review_required is not True or report.execution_allowed is not False:
            raise IntegratedStoreError("research_ranking_execution_authority_invalid")

        account_guard_references = {}
        if account_guard_event_id is not None:
            for opportunity in rows:
                account_guard_references[opportunity.opportunity_id] = (
                    self._resolve_account_guard_reference(
                        account_guard_event_id, opportunity.opportunity_id,
                        asdict(opportunity), expected_recorded_at_utc=now_utc,
                        valid_at_utc=now_utc,
                    )
                )
        source_revisions = tuple(
            (source_id, revisions[source_id])
            for source_id in sorted(used_source_ids)
            if source_id in revisions
        )
        source_health_states = tuple(
            (source_id, source_health.get(source_id, "SOURCE_HEALTH_MISSING"))
            for source_id in sorted(used_source_ids)
        )
        payload = {
            "schema_version": "MGX_RESEARCH_OPPORTUNITY_RANKING_V1",
            "run_id": event_id,
            "as_of_utc": report.as_of_utc,
            "opportunity_count": len(rows),
            "context_count": len(contexts_by_opportunity),
            "source_revisions": [list(row) for row in source_revisions],
            "source_health_states": [list(row) for row in source_health_states],
            "dq_evidence_status_by_opportunity": dq_statuses,
            "dq_evidence_inputs_by_opportunity": dq_evidence_inputs,
            "account_guard_references": account_guard_references,
            "evidence_ids": sorted({
                evidence.evidence_id
                for opportunity in rows
                for evidence in (
                    tuple(opportunity.supporting_evidence)
                    + tuple(opportunity.contradictory_evidence)
                )
            }),
            "opportunities": [
                asdict(opportunity) for opportunity in rows
            ],
            "contexts_by_opportunity": {
                opportunity_id: asdict(context)
                for opportunity_id, context in sorted(contexts_by_opportunity.items())
            },
            "report": asdict(report),
            "human_review_required": True,
            "execution_allowed": False,
            "actor_ref_is_authenticated": False,
        }
        try:
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise IntegratedStoreError(
                "research_ranking_payload_not_finite_json"
            ) from exc

        event = self.phase3.append(
            event_id=event_id,
            event_type="analysis_run",
            subject_id=event_id,
            actor_ref=actor_ref,
            recorded_at_utc=now_utc,
            idempotency_key=idempotency_key,
            payload=payload,
        )
        if not self.verify():
            raise IntegratedStoreError(
                "integrated_journal_integrity_failed_after_research_ranking"
            )
        return PersistedResearchRankingResult(
            report=report,
            event=event,
            source_revisions=source_revisions,
            source_health_states=source_health_states,
        )

    def validate_provider_batch(self, batch, *, request):
        """Validate a normalized batch against the exact registered source revision."""
        from mgx.provider_adapter import (
            ProviderAdapterError, ProviderBatch, validate_provider_batch,
        )
        if not isinstance(batch, ProviderBatch):
            raise ProviderAdapterError("provider_batch_type_required")
        if not isinstance(batch.source_id, str) or not batch.source_id.strip():
            raise ProviderAdapterError("batch_source_id_required")
        revision, source = self.sources.get(batch.source_id)
        return validate_provider_batch(
            batch, request=request, source=source,
            expected_source_revision=revision,
        )

    @staticmethod
    def _parse_utc(value: str, field: str) -> datetime:
        if not isinstance(value, str) or not value.strip():
            raise IntegratedStoreError(f"{field}_required")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise IntegratedStoreError(f"{field}_invalid") from exc
        if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
            raise IntegratedStoreError(f"{field}_must_be_utc")
        return parsed.astimezone(timezone.utc)

    def ingest_provider_batch(
        self, batch, *, request, actor_ref: str, recorded_at_utc: str,
    ) -> ProviderIngestResult:
        """Validate and append a complete provider batch to the canonical journal.

        This stores caller-supplied normalized data only. It does not fetch a
        provider, create a health observation, or mark the source connected.
        """
        from mgx.provider_adapter import ProviderAdapterError
        validation = self.validate_provider_batch(batch, request=request)
        if not validation.promotion_eligible:
            return ProviderIngestResult(validation, False, None)
        recorded = self._parse_utc(recorded_at_utc, "recorded_at_utc")
        received = self._parse_utc(batch.received_at_utc, "batch_received_at_utc")
        if recorded < received:
            raise IntegratedStoreError("journal_record_time_before_provider_batch_receive")
        records = []
        for record in batch.records:
            processed = self._parse_utc(record.processing_time_utc, "record_processing_time_utc")
            if recorded < processed:
                raise IntegratedStoreError("journal_record_time_before_record_processing")
            item = asdict(record)
            item["quality_status"] = record.quality_status.value
            records.append(item)
        payload = {
            "schema_version": "MGX_PROVIDER_BATCH_V1",
            "request": asdict(request),
            "source_id": batch.source_id,
            "source_revision": batch.source_revision,
            "adapter_id": batch.adapter_id,
            "adapter_version": batch.adapter_version,
            "source_version": batch.source_version,
            "rights_basis": batch.rights_basis,
            "received_at_utc": batch.received_at_utc,
            "complete": batch.complete,
            "records": records,
            "validation": {
                "disposition": validation.disposition,
                "accepted_record_ids": list(validation.accepted_record_ids),
                "promotion_eligible": validation.promotion_eligible,
            },
        }
        request_identity = {
            "payload": payload, "actor_ref": actor_ref,
            "recorded_at_utc": recorded.isoformat().replace("+00:00", "Z"),
        }
        try:
            digest = hashlib.sha256(
                json.dumps(request_identity, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, allow_nan=False).encode("utf-8")
            ).hexdigest()
        except (TypeError, ValueError) as exc:
            raise ProviderAdapterError("provider_batch_payload_not_canonical_json") from exc
        event = self.phase3.append(
            event_id=f"provider-batch:{digest[:48]}",
            event_type="market_data_batch",
            subject_id=request.request_id,
            actor_ref=actor_ref,
            recorded_at_utc=recorded.isoformat().replace("+00:00", "Z"),
            idempotency_key=f"provider-batch:{digest}",
            payload=payload,
        )
        return ProviderIngestResult(validation, True, event)

    def list_provider_batches_page(
        self, *, after_sequence: int = 0, limit: int = 100,
    ):
        """Return one journal page plus a cursor that includes non-market events.

        Pagination is over the canonical journal sequence, not only filtered
        market-data events. This prevents a consumer from becoming stuck when
        a page contains only other MGX event types.
        """
        if (isinstance(after_sequence, bool) or not isinstance(after_sequence, int)
                or after_sequence < 0):
            raise IntegratedStoreError("after_sequence_must_be_nonnegative_integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 999:
            raise IntegratedStoreError("limit_out_of_range")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        # Fetch one look-ahead event so has_more is exact, not a guess based
        # on a page that happens to be full.
        lookahead = self.phase3.list_events(
            after_sequence=after_sequence, limit=limit + 1,
        )
        has_more = len(lookahead) > limit
        journal_page = lookahead[:limit]
        next_after_sequence = (
            journal_page[-1].sequence if journal_page else after_sequence
        )
        batches = tuple(
            event for event in journal_page
            if event.event_type == "market_data_batch"
        )
        return batches, next_after_sequence, has_more

    def list_provider_batches(self, *, after_sequence: int = 0, limit: int = 100):
        """Backward-compatible filtered view of a single journal page."""
        batches, _, _ = self.list_provider_batches_page(
            after_sequence=after_sequence, limit=limit,
        )
        return batches

    def _resolve_technical_research_reference(self, technical_event_id, evaluation_rows):
        """Validate the exact persisted technical assembly linked to one gate decision."""
        import re

        if not isinstance(technical_event_id, str) or not technical_event_id.strip():
            raise IntegratedStoreError("technical_research_event_id_required")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        try:
            event = self.phase3.get_event(technical_event_id)
        except Phase3StoreError as exc:
            raise IntegratedStoreError("technical_research_event_lookup_failed") from exc
        if event is None:
            raise IntegratedStoreError("technical_research_event_not_found")
        payload = event.payload
        opportunity_id = payload.get("opportunity_id")
        hypothesis = payload.get("hypothesis")
        snapshot_ids = payload.get("snapshot_record_ids")
        supporting_ids = payload.get("supporting_record_ids")
        counter_ids = payload.get("counter_evidence_record_ids")
        evidence_hash = payload.get("gfimac_evidence_hash")
        if (event.event_type != "analysis_run"
                or event.event_id != technical_event_id
                or event.subject_id != opportunity_id
                or payload.get("schema_version") != "mgx.technical_research_assembly.v1"
                or payload.get("human_review_required") is not True
                or payload.get("execution_allowed") is not False
                or not isinstance(opportunity_id, str) or not opportunity_id.strip()
                or not isinstance(hypothesis, dict)
                or hypothesis.get("hypothesis_id") != opportunity_id
                or not isinstance(hypothesis.get("instrument_id"), str)
                or not hypothesis.get("instrument_id").strip()
                or not isinstance(snapshot_ids, list) or not snapshot_ids
                or any(not isinstance(value, str) or not value.strip() for value in snapshot_ids)
                or len(snapshot_ids) != len(set(snapshot_ids))
                or not isinstance(supporting_ids, list) or not supporting_ids
                or any(not isinstance(value, str) or not value.strip() for value in supporting_ids)
                or len(supporting_ids) != len(set(supporting_ids))
                or not isinstance(counter_ids, list)
                or any(not isinstance(value, str) or not value.strip() for value in counter_ids)
                or len(counter_ids) != len(set(counter_ids))
                or set(supporting_ids).intersection(counter_ids)
                or set(supporting_ids).union(counter_ids).difference(snapshot_ids)
                or not isinstance(evidence_hash, str)
                or not re.fullmatch(r"[0-9a-fA-F]{64}", evidence_hash)):
            raise IntegratedStoreError("technical_research_event_invalid")
        if not isinstance(evaluation_rows, list) or len(evaluation_rows) != 1:
            raise IntegratedStoreError("technical_research_reference_requires_single_evaluation")
        row = evaluation_rows[0]
        if not isinstance(row, dict) or row.get("opportunity_id") != opportunity_id:
            raise IntegratedStoreError("technical_research_opportunity_reference_mismatch")
        account = row.get("account_risk")
        if not isinstance(account, dict):
            raise IntegratedStoreError("technical_research_account_risk_reference_missing")
        council = row.get("pre_trade_council")
        if council is not None and (
            council.get("proposal_id") != opportunity_id
            or council.get("instrument_id") != hypothesis.get("instrument_id")
            or council.get("side") != hypothesis.get("direction")
            or council.get("timeframe") != hypothesis.get("timeframe")
            or council.get("as_of_utc") != payload.get("recorded_snapshot_as_of_utc")
            or council.get("dataset_hash") != evidence_hash
        ):
            raise IntegratedStoreError("technical_research_council_reference_mismatch")
        strategy = row.get("strategy_validation")
        if strategy is not None and (
            strategy.get("instrument_id") != hypothesis.get("instrument_id")
            or strategy.get("as_of_utc") != payload.get("recorded_snapshot_as_of_utc")
        ):
            raise IntegratedStoreError("technical_research_strategy_reference_mismatch")
        if row.get("research_disposition") == "READY_FOR_HUMAN_REVIEW":
            if (account.get("guard") is None
                    or account["guard"].get("compliance_status") not in {"PASS", "PASS_VERIFIED_RULESET"}
                    or account["guard"].get("blockers")
                    or account.get("permission_decision") is None
                    or account["permission_decision"].get("status") not in {"APPROVED", "APPROVED_WITH_LIMITS"}):
                raise IntegratedStoreError("technical_research_ready_without_account_survival_pass")
        return {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "sequence": event.sequence,
            "event_hash": event.event_hash,
            "opportunity_id": opportunity_id,
            "hypothesis_id": hypothesis["hypothesis_id"],
            "instrument_id": hypothesis["instrument_id"],
            "snapshot_as_of_utc": payload.get("recorded_snapshot_as_of_utc"),
            "snapshot_record_ids": snapshot_ids,
            "gfimac_evidence_hash": evidence_hash,
        }

    def _resolve_research_ranking_reference(
        self, ranking_event_id, evaluation_rows, *, finalized_at_utc=None,
    ):
        """Validate an immutable analysis_run reference and exact opportunity identity."""
        if not isinstance(ranking_event_id, str) or not ranking_event_id.strip():
            raise IntegratedStoreError("research_ranking_event_id_required")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        try:
            event = self.phase3.get_event(ranking_event_id)
        except Phase3StoreError as exc:
            raise IntegratedStoreError("research_ranking_event_lookup_failed") from exc
        if event is None:
            raise IntegratedStoreError("research_ranking_event_not_found")
        payload = event.payload
        if (event.event_type != "analysis_run"
                or event.event_id != ranking_event_id
                or event.subject_id != ranking_event_id
                or payload.get("schema_version") != "MGX_RESEARCH_OPPORTUNITY_RANKING_V1"
                or payload.get("run_id") != ranking_event_id
                or payload.get("human_review_required") is not True
                or payload.get("execution_allowed") is not False):
            raise IntegratedStoreError("research_ranking_event_invalid")
        opportunities = payload.get("opportunities")
        if not isinstance(opportunities, list):
            raise IntegratedStoreError("research_ranking_opportunity_manifest_invalid")
        by_id = {}
        for opportunity in opportunities:
            if not isinstance(opportunity, dict):
                raise IntegratedStoreError("research_ranking_opportunity_manifest_invalid")
            opportunity_id = opportunity.get("opportunity_id")
            if not isinstance(opportunity_id, str) or not opportunity_id.strip():
                raise IntegratedStoreError("research_ranking_opportunity_manifest_invalid")
            if opportunity_id in by_id:
                raise IntegratedStoreError("research_ranking_opportunity_manifest_duplicate")
            by_id[opportunity_id] = opportunity
        for row in evaluation_rows:
            if not isinstance(row, dict):
                raise IntegratedStoreError("research_gate_evaluation_invalid")
            opportunity = by_id.get(row.get("opportunity_id"))
            if opportunity is None:
                raise IntegratedStoreError("research_ranking_opportunity_reference_mismatch")
            if row.get("research_disposition") == "READY_FOR_HUMAN_REVIEW":
                ranking_report = payload.get("report")
                scan_report = ranking_report.get("scan") if isinstance(ranking_report, dict) else None
                best_opportunities = (
                    scan_report.get("best_opportunities")
                    if isinstance(scan_report, dict) else None
                )
                if not isinstance(best_opportunities, list):
                    raise IntegratedStoreError("research_ranking_result_manifest_invalid")
                ranked_candidates = [
                    candidate for candidate in best_opportunities
                    if isinstance(candidate, dict)
                    and candidate.get("opportunity_id") == row.get("opportunity_id")
                    and candidate.get("disposition") == "CANDIDATE_FOR_HUMAN_REVIEW"
                ]
                if len(ranked_candidates) != 1:
                    raise IntegratedStoreError(
                        "ready_research_opportunity_not_ranked_for_human_review"
                    )
                guard_refs = payload.get("account_guard_references")
                guard_ref = (
                    guard_refs.get(row.get("opportunity_id"))
                    if isinstance(guard_refs, dict) else None
                )
                if not isinstance(guard_ref, dict):
                    raise IntegratedStoreError(
                        "ready_research_account_guard_reference_required"
                    )
                expected_guard_ref = self._resolve_account_guard_reference(
                    guard_ref.get("event_id"), row.get("opportunity_id"), opportunity,
                    expected_recorded_at_utc=payload.get("as_of_utc"),
                    valid_at_utc=finalized_at_utc or payload.get("as_of_utc"),
                )
                if guard_ref != expected_guard_ref:
                    raise IntegratedStoreError(
                        "ready_research_account_guard_reference_integrity_mismatch"
                    )
                guard_event = self.phase3.get_event(guard_ref.get("event_id"))
                guard_rows = (
                    [item for item in guard_event.payload.get("evaluations", [])
                     if isinstance(item, dict)
                     and item.get("opportunity_id") == row.get("opportunity_id")]
                    if guard_event is not None else []
                )
                guard_account = (
                    guard_rows[0].get("account_risk")
                    if len(guard_rows) == 1 else None
                )
                final_account = row.get("account_risk")
                if (not isinstance(guard_account, dict)
                        or not isinstance(final_account, dict)
                        or not isinstance(guard_account.get("account_id"), str)
                        or not guard_account.get("account_id")
                        or guard_account.get("account_id") != final_account.get("account_id")):
                    raise IntegratedStoreError(
                        "research_account_guard_identity_mismatch"
                    )
                if expected_guard_ref["sequence"] >= event.sequence:
                    raise IntegratedStoreError(
                        "research_account_guard_reference_not_prior_to_ranking"
                    )
            strategy = row.get("strategy_validation")
            if strategy is not None:
                if (not isinstance(strategy, dict)
                        or strategy.get("strategy_id") != opportunity.get("strategy_id")
                        or strategy.get("instrument_id") != opportunity.get("instrument_id")
                        or strategy.get("as_of_utc") != opportunity.get("as_of_utc")):
                    raise IntegratedStoreError("research_ranking_strategy_reference_mismatch")
            council = row.get("pre_trade_council")
            if council is not None:
                if (not isinstance(council, dict)
                        or council.get("proposal_id") != opportunity.get("opportunity_id")
                        or council.get("instrument_id") != opportunity.get("instrument_id")
                        or council.get("as_of_utc") != opportunity.get("as_of_utc")):
                    raise IntegratedStoreError("research_ranking_council_reference_mismatch")
        return {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "sequence": event.sequence,
            "event_hash": event.event_hash,
        }

    def list_research_gate_decisions_page(
        self, *, after_sequence: int = 0, limit: int = 100,
    ):
        """Return persisted research-gate decisions with canonical journal cursors."""
        if (isinstance(after_sequence, bool) or not isinstance(after_sequence, int)
                or after_sequence < 0):
            raise IntegratedStoreError("after_sequence_must_be_nonnegative_integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 999:
            raise IntegratedStoreError("limit_out_of_range")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        lookahead = self.phase3.list_events(
            after_sequence=after_sequence, limit=limit + 1,
        )
        has_more = len(lookahead) > limit
        journal_page = lookahead[:limit]
        next_after_sequence = (
            journal_page[-1].sequence if journal_page else after_sequence
        )
        decisions = tuple(
            event for event in journal_page
            if event.event_type == "research_gate_decision"
        )
        for decision in decisions:
            ranking_reference = decision.payload.get("ranking_reference")
            if ranking_reference is not None:
                if not isinstance(ranking_reference, dict):
                    raise IntegratedStoreError("research_ranking_reference_invalid")
                expected = self._resolve_research_ranking_reference(
                    ranking_reference.get("event_id"),
                    decision.payload.get("evaluations", []),
                    finalized_at_utc=decision.recorded_at_utc,
                )
                if expected["sequence"] >= decision.sequence:
                    raise IntegratedStoreError("research_ranking_reference_not_prior_to_decision")
                if ranking_reference != expected:
                    raise IntegratedStoreError("research_ranking_reference_integrity_mismatch")
        return decisions, next_after_sequence, has_more

    def load_provider_records(
        self, *, as_of_utc: str, after_sequence: int = 0, page_size: int = 500,
    ):
        """Replay only batches and source revisions known at the requested instant."""
        from mgx.gfimac import DataRecord, DataStatus
        cutoff = self._parse_utc(as_of_utc, "as_of_utc")
        if isinstance(after_sequence, bool) or not isinstance(after_sequence, int) or after_sequence < 0:
            raise IntegratedStoreError("after_sequence_must_be_nonnegative_integer")
        if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 1000:
            raise IntegratedStoreError("page_size_out_of_range")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        _, _, source_revisions = self.gfimac_snapshot_details(
            as_of_utc=cutoff.isoformat().replace("+00:00", "Z")
        )
        records = []
        cursor = after_sequence
        while True:
            page = self.phase3.list_events(after_sequence=cursor, limit=page_size)
            if not page:
                break
            for event in page:
                cursor = event.sequence
                if event.event_type != "market_data_batch":
                    continue
                event_time = self._parse_utc(event.recorded_at_utc, "event_recorded_at_utc")
                if event_time > cutoff:
                    continue
                payload = event.payload
                source_id = payload.get("source_id")
                if not isinstance(source_id, str) or not source_id:
                    raise IntegratedStoreError("persisted_provider_source_id_invalid")
                if source_id not in source_revisions:
                    raise IntegratedStoreError("provider_source_not_registered_at_replay_time")
                if payload.get("source_revision") != source_revisions[source_id]:
                    continue
                if payload.get("validation", {}).get("promotion_eligible") is not True:
                    raise IntegratedStoreError("unapproved_provider_batch_in_journal")
                raw_records = payload.get("records")
                if not isinstance(raw_records, list):
                    raise IntegratedStoreError("persisted_provider_records_malformed")
                for raw in raw_records:
                    if not isinstance(raw, dict):
                        raise IntegratedStoreError("persisted_provider_record_malformed")
                    item = dict(raw)
                    try:
                        item["quality_status"] = DataStatus(item["quality_status"])
                        record = DataRecord(**item)
                        record.validate()
                    except (KeyError, TypeError, ValueError) as exc:
                        raise IntegratedStoreError("persisted_provider_record_invalid") from exc
                    records.append(record)
            if len(page) < page_size:
                break
        return tuple(records)

    def fuse_persisted_gfimac_evidence(
        self, *, policies, as_of_utc: str, after_sequence: int = 0,
        page_size: int = 500, **kwargs,
    ):
        """Replay time-bounded provider records through strict GFIMAC source-health gates."""
        records = self.load_provider_records(
            as_of_utc=as_of_utc, after_sequence=after_sequence, page_size=page_size,
        )
        return self.fuse_evidence(
            records, policies=policies, as_of_utc=as_of_utc, **kwargs,
        )


def _report(path: Path) -> IntegratedBackupReport:
    if not path.is_file():
        raise IntegratedStoreError("integrated_backup_file_missing")
    try:
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as conn:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise IntegratedStoreError("sqlite_integrity_check_failed")
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            triggers = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                ).fetchall()
            }
        required_tables = {"mgx_events", "source_events"}
        required_triggers = {
            "mgx_events_no_update", "mgx_events_no_delete",
            "source_events_no_update", "source_events_no_delete",
        }
        if not required_tables.issubset(tables):
            raise IntegratedStoreError("integrated_backup_missing_journal_table")
        if not required_triggers.issubset(triggers):
            raise IntegratedStoreError("integrated_backup_missing_append_only_trigger")
        store = MGXIntegratedStore(path)
        if not store.verify():
            raise IntegratedStoreError("integrated_backup_hash_chain_invalid")
        return IntegratedBackupReport(
            str(path), store.phase3.count, store.phase3.head_hash,
            store.sources.event_count, store.sources.head_hash, True,
        )
    except IntegratedStoreError:
        raise
    except (sqlite3.Error, Phase3StoreError, SourceHealthError, OSError, ValueError) as exc:
        raise IntegratedStoreError("integrated_backup_unreadable_or_invalid") from exc


def _publish_no_overwrite(temp: Path, target: Path) -> None:
    os.link(temp, target)
    temp.unlink()
    try:
        directory_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError:
        pass


def create_verified_integrated_backup(
    store: MGXIntegratedStore, destination: str | Path
) -> IntegratedBackupReport:
    """Take one consistent SQLite snapshot containing both complete journals."""
    if not isinstance(store, MGXIntegratedStore):
        raise TypeError("store_must_be_MGXIntegratedStore")
    source = Path(store.path).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise IntegratedStoreError("backup_destination_must_differ_from_live_store")
    if target.exists():
        raise IntegratedStoreError("backup_destination_exists_refusing_overwrite")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        source_conn = sqlite3.connect(store.path, timeout=10.0)
        backup_conn = sqlite3.connect(temp)
        try:
            source_conn.backup(backup_conn)
        finally:
            backup_conn.close()
            source_conn.close()
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        report = _report(temp)
        _publish_no_overwrite(temp, target)
        return IntegratedBackupReport(
            str(target), report.phase3_event_count, report.phase3_head_hash,
            report.source_event_count, report.source_head_hash, True,
        )
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def verify_integrated_backup(path: str | Path) -> IntegratedBackupReport:
    """Verify SQLite integrity and both append-only hash chains."""
    return _report(Path(path).expanduser().resolve())


def restore_verified_integrated_backup(
    backup_path: str | Path, destination: str | Path
) -> IntegratedBackupReport:
    """Restore both journals to a new file; existing files are never overwritten."""
    source = Path(backup_path).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise IntegratedStoreError("restore_destination_must_differ_from_backup")
    if target.exists():
        raise IntegratedStoreError("restore_destination_exists_refusing_overwrite")
    verified = verify_integrated_backup(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".restore", dir=target.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        with source.open("rb") as src, temp.open("wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        restored = _report(temp)
        expected = (
            verified.phase3_event_count, verified.phase3_head_hash,
            verified.source_event_count, verified.source_head_hash,
        )
        actual = (
            restored.phase3_event_count, restored.phase3_head_hash,
            restored.source_event_count, restored.source_head_hash,
        )
        if actual != expected:
            raise IntegratedStoreError("restored_journals_do_not_match_verified_backup")
        _publish_no_overwrite(temp, target)
        return IntegratedBackupReport(
            str(target), restored.phase3_event_count, restored.phase3_head_hash,
            restored.source_event_count, restored.source_head_hash, True,
        )
    except Exception:
        temp.unlink(missing_ok=True)
        raise


