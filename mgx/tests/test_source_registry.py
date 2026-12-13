import unittest
from dataclasses import replace

from mgx.source_registry import (
    CANDIDATE_SOURCES, SourceDefinition, SourceRegistryError,
    source_status_summary, validate_catalogue, validate_source,
)


class SourceRegistryTests(unittest.TestCase):
    def test_candidate_catalogue_is_valid_and_all_sources_are_unconfigured(self):
        items = validate_catalogue(CANDIDATE_SOURCES)
        self.assertEqual(len(items), 25)
        summary = source_status_summary(items)
        self.assertEqual(summary["NOT_CONFIGURED"], 25)
        self.assertEqual(summary["CONNECTED"], 0)
        self.assertEqual(summary["TESTED"], 0)

    def test_candidate_sources_have_no_live_connectivity_claim(self):
        for source in CANDIDATE_SOURCES:
            with self.subTest(source=source.source_id):
                self.assertFalse(source.connectivity_verified)
                self.assertFalse(source.terms_reviewed)
                self.assertIsNone(source.verification_evidence_id)
                self.assertIsNone(source.last_verified_at_utc)

    def test_connected_requires_terms_review_and_evidence(self):
        candidate = CANDIDATE_SOURCES[0]
        with self.assertRaisesRegex(SourceRegistryError, "terms review"):
            validate_source(replace(candidate, status="CONNECTED"))
        with self.assertRaisesRegex(SourceRegistryError, "verified evidence"):
            validate_source(replace(candidate, status="CONNECTED", terms_reviewed=True))

    def test_connected_source_with_complete_evidence_is_valid_metadata(self):
        candidate = CANDIDATE_SOURCES[0]
        connected = replace(
            candidate, status="CONNECTED", terms_reviewed=True,
            connectivity_verified=True, verification_evidence_id="audit-123",
            last_verified_at_utc="2026-12-11T10:00:00Z",
        )
        validate_source(connected)

    def test_not_configured_cannot_claim_verification(self):
        candidate = CANDIDATE_SOURCES[0]
        with self.assertRaisesRegex(SourceRegistryError, "cannot carry connectivity"):
            validate_source(replace(candidate, connectivity_verified=True))

    def test_url_must_be_https_and_credential_free(self):
        candidate = CANDIDATE_SOURCES[0]
        for url in ("http://example.com", "https://user:pass@example.com",
                    "https://example.com/?token=secret", "https://example.com/#fragment"):
            with self.subTest(url=url):
                with self.assertRaises(SourceRegistryError):
                    validate_source(replace(candidate, base_url=url))

    def test_unknown_category_and_access_method_are_rejected(self):
        candidate = CANDIDATE_SOURCES[0]
        with self.assertRaisesRegex(SourceRegistryError, "categories"):
            validate_source(replace(candidate, categories=("made_up",)))
        with self.assertRaisesRegex(SourceRegistryError, "access_method"):
            validate_source(replace(candidate, access_method="SCRAPE"))

    def test_duplicate_ids_and_hosts_are_rejected(self):
        with self.assertRaisesRegex(SourceRegistryError, "duplicate source_id"):
            validate_catalogue((CANDIDATE_SOURCES[0], replace(CANDIDATE_SOURCES[1], source_id=CANDIDATE_SOURCES[0].source_id)))
        with self.assertRaisesRegex(SourceRegistryError, "duplicate source host"):
            validate_catalogue((CANDIDATE_SOURCES[0], replace(CANDIDATE_SOURCES[1], base_url="https://tradingeconomics.com/other")))

    def test_invalid_non_utc_verification_timestamp_is_rejected(self):
        candidate = CANDIDATE_SOURCES[0]
        source = replace(candidate, status="TESTED", terms_reviewed=True,
                         connectivity_verified=True, verification_evidence_id="audit-1",
                         last_verified_at_utc="2026-12-11T10:00:00+02:00")
        with self.assertRaisesRegex(SourceRegistryError, "must be UTC"):
            validate_source(source)

    def test_empty_catalogue_is_rejected(self):
        with self.assertRaisesRegex(SourceRegistryError, "must not be empty"):
            validate_catalogue(())


if __name__ == "__main__":
    unittest.main()
