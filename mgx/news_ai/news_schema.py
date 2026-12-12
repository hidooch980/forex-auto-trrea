"""Localized market-news article contract.

Content must be translated/reviewed by an editor or trusted provider. This
module deliberately does not machine-translate financial claims.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from typing import Any
from urllib.parse import urlsplit

SUPPORTED_LOCALES = ("fa", "en", "ar", "tr")
REQUIRED_LOCALIZED_FIELDS = ("title", "summary", "analysis")
NEWS_CATEGORIES = {"forex", "gold", "macro", "central_banks", "economic_calendar", "inflation", "employment", "analysis"}


def _localized(value: Any, field: str) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be a locale-to-text object")
    result: dict[str, str] = {}
    for locale, text in value.items():
        if locale not in SUPPORTED_LOCALES:
            raise ValueError(f"unsupported locale in {field}: {locale}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{field}.{locale} must be non-empty text")
        result[locale] = text.strip()
    if "fa" not in result and "en" not in result:
        raise ValueError(f"{field} must include Persian or English source text")
    return result


def validate_news_article(article: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize one provider/editor-supplied article."""
    if not isinstance(article, dict):
        raise ValueError("article must be an object")
    article_id = str(article.get("id", "")).strip()
    source = str(article.get("source", "")).strip()
    url = str(article.get("url", "")).strip()
    try:
        parsed_url = urlsplit(url)
        _ = parsed_url.port  # Reject malformed and out-of-range ports.
        valid_url = (
            parsed_url.scheme == "https"
            and bool(parsed_url.hostname)
            and parsed_url.username is None
            and parsed_url.password is None
        )
    except ValueError:
        valid_url = False
    if not article_id or not source or not valid_url:
        raise ValueError("article requires id, source and a valid credential-free https url")
    published_at = article.get("published_at")
    if not isinstance(published_at, datetime) or published_at.tzinfo is None or published_at.utcoffset() is None:
        raise ValueError("published_at must be a timezone-aware datetime")
    impact = str(article.get("impact", "medium")).lower()
    if impact not in {"high", "medium", "low"}:
        raise ValueError("impact must be high, medium or low")
    category = str(article.get("category", "macro")).strip().lower()
    if category not in NEWS_CATEGORIES:
        raise ValueError("unsupported news category")
    sentiment = str(article.get("sentiment", "neutral")).lower()
    if sentiment not in {"positive", "neutral", "negative"}:
        raise ValueError("sentiment must be positive, neutral or negative")
    localized = {
        field: _localized(article.get(field), field)
        for field in REQUIRED_LOCALIZED_FIELDS
    }
    currencies = article.get("currencies", [])
    if not isinstance(currencies, (list, tuple, set)):
        raise ValueError("currencies must be a list")
    if any(not isinstance(item, str) or not item.strip() for item in currencies):
        raise ValueError("currencies must contain non-empty text codes")
    normalized_currencies = sorted({item.strip().upper() for item in currencies})
    if any(not item.isascii() or not item.isalnum() or not 2 <= len(item) <= 12
           for item in normalized_currencies):
        raise ValueError("currencies must contain 2-12 character alphanumeric codes")
    available = sorted(set.intersection(*(set(v) for v in localized.values())))
    return {
        "id": article_id,
        "source": source,
        "url": url,
        "published_at": published_at,
        "category": category,
        "impact": impact,
        "sentiment": sentiment,
        "currencies": normalized_currencies,
        "localized": localized,
        "available_locales": available,
    }


def build_news_provenance_envelope(
    normalized_article: dict[str, Any], *,
    publisher_id: str,
    observed_at: datetime,
    classification_method: str,
    reviewer_ref: str | None = None,
    model_version: str | None = None,
    classification_confidence: str | int | float | None = None,
) -> dict[str, Any]:
    """Build auditable provenance for article content and its classifications.

    Sentiment/impact remain contextual metadata, never a trade signal.
    """
    if not isinstance(normalized_article, dict) or not normalized_article.get("id"):
        raise ValueError("normalized_article_required")
    publisher = str(publisher_id).strip()
    if not publisher:
        raise ValueError("publisher_id_required")
    if not isinstance(observed_at, datetime) or observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("observed_at_must_be_timezone_aware")
    published = normalized_article.get("published_at")
    if not isinstance(published, datetime) or published.tzinfo is None or published.utcoffset() is None:
        raise ValueError("published_at_must_be_timezone_aware")
    observed_utc = observed_at.astimezone(timezone.utc)
    published_utc = published.astimezone(timezone.utc)
    if observed_utc < published_utc:
        raise ValueError("observed_at_before_published_at")
    method = str(classification_method).strip().upper()
    if method not in {"PUBLISHER", "EDITOR", "MODEL"}:
        raise ValueError("classification_method_invalid")
    reviewer = str(reviewer_ref or "").strip() or None
    model = str(model_version or "").strip() or None
    if method == "EDITOR" and not reviewer:
        raise ValueError("editor_classification_requires_reviewer_ref")
    if method == "MODEL" and not model:
        raise ValueError("model_classification_requires_version")
    confidence = None
    if classification_confidence is not None:
        try:
            confidence_value = Decimal(str(classification_confidence))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("classification_confidence_invalid") from exc
        if not confidence_value.is_finite() or confidence_value < 0 or confidence_value > 1:
            raise ValueError("classification_confidence_out_of_range")
        confidence = format(confidence_value, "f")
    payload = json.dumps(
        normalized_article, sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), default=lambda value: value.isoformat() if isinstance(value, datetime) else str(value),
    ).encode("utf-8")
    return {
        "publisher_id": publisher,
        "observed_at_utc": observed_utc.isoformat().replace("+00:00", "Z"),
        "published_at_utc": published_utc.isoformat().replace("+00:00", "Z"),
        "content_sha256": hashlib.sha256(payload).hexdigest(),
        "classification_method": method,
        "reviewer_ref": reviewer,
        "model_version": model,
        "classification_confidence": confidence,
        "sentiment_role": "CONTEXT_ONLY",
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
    }


def article_for_locale(article: dict[str, Any], locale: str) -> dict[str, Any]:
    """Return one locale view, with explicit fallback metadata (never auto-translate)."""
    locale = locale if locale in SUPPORTED_LOCALES else "fa"
    normalized = validate_news_article(article) if "localized" not in article else article
    content = normalized["localized"]
    selected = locale
    if not all(locale in content[field] for field in REQUIRED_LOCALIZED_FIELDS):
        selected = "en" if all("en" in content[field] for field in REQUIRED_LOCALIZED_FIELDS) else "fa"
    return {
        **{key: value for key, value in normalized.items() if key != "localized"},
        **{field: content[field][selected] for field in REQUIRED_LOCALIZED_FIELDS},
        "requested_locale": locale,
        "content_locale": selected,
        "translation_fallback": selected != locale,
    }
