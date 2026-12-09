from __future__ import annotations

import unittest
from datetime import datetime, timezone

from modules.news_ai.news_schema import (
    build_news_provenance_envelope,
    validate_news_article,
)


class NewsProvenanceContractTests(unittest.TestCase):
    def article(self, url="https://publisher.example/article"):
        return {
            "id": "article-1",
            "source": "Publisher Example",
            "url": url,
            "published_at": datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc),
            "category": "macro",
            "impact": "high",
            "sentiment": "positive",
            "currencies": ["USD"],
            "title": {"en": "Headline"},
            "summary": {"en": "Summary"},
            "analysis": {"en": "Analysis"},
        }

    def test_http_article_url_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "https url"):
            validate_news_article(self.article("http://publisher.example/article"))

    def test_editor_classification_requires_reviewer_and_hashes_content(self):
        article = validate_news_article(self.article())
        with self.assertRaisesRegex(ValueError, "reviewer_ref"):
            build_news_provenance_envelope(
                article, publisher_id="PUBLISHER_1",
                observed_at=datetime(2026, 12, 9, 9, 5, tzinfo=timezone.utc),
                classification_method="EDITOR",
            )
        envelope = build_news_provenance_envelope(
            article, publisher_id="PUBLISHER_1",
            observed_at=datetime(2026, 12, 9, 9, 5, tzinfo=timezone.utc),
            classification_method="EDITOR", reviewer_ref="editor-7",
        )
        self.assertEqual(len(envelope["content_sha256"]), 64)
        self.assertEqual(envelope["sentiment_role"], "CONTEXT_ONLY")
        self.assertEqual(envelope["trade_signal"], "NO_TRADE")
        self.assertFalse(envelope["execution_allowed"])

    def test_model_classification_requires_version_and_valid_confidence(self):
        article = validate_news_article(self.article())
        observed = datetime(2026, 12, 9, 9, 5, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "model_classification_requires_version"):
            build_news_provenance_envelope(
                article, publisher_id="PUBLISHER_1", observed_at=observed,
                classification_method="MODEL",
            )
        with self.assertRaisesRegex(ValueError, "confidence_out_of_range"):
            build_news_provenance_envelope(
                article, publisher_id="PUBLISHER_1", observed_at=observed,
                classification_method="MODEL", model_version="finbert-v1",
                classification_confidence="1.2",
            )

    def test_observation_cannot_precede_publication(self):
        article = validate_news_article(self.article())
        with self.assertRaisesRegex(ValueError, "observed_at_before_published_at"):
            build_news_provenance_envelope(
                article, publisher_id="PUBLISHER_1",
                observed_at=datetime(2026, 12, 9, 8, 59, tzinfo=timezone.utc),
                classification_method="PUBLISHER",
            )


if __name__ == "__main__":
    unittest.main()
