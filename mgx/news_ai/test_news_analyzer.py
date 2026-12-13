from datetime import datetime, timedelta, timezone
from news_analyzer import analyze_news, pair_sentiment, score_article


def test_article_sentiment_direction():
    assert score_article("Strong growth beats forecast") > 0
    assert score_article("Weak decline and recession risk") < 0


def test_currency_and_pair_sentiment():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = analyze_news([
        {"id": "sentiment-usd-1", "source": "TEST_SOURCE",
         "title": "Strong growth beats forecast", "currencies": ["USD"],
         "published_at": now, "impact": "high"},
        {"id": "sentiment-eur-1", "source": "TEST_SOURCE",
         "title": "Weak decline", "currencies": ["EUR"],
         "published_at": now, "impact": "medium"},
    ], now=now)
    assert result["available"]
    assert pair_sentiment(result, "EURUSD") < 0


def test_stale_and_undated_articles_are_excluded():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = analyze_news([
        {"id": "stale-1", "source": "TEST_SOURCE",
         "title": "Strong growth", "currencies": ["USD"],
         "published_at": now - timedelta(days=3)},
        {"id": "undated-1", "source": "TEST_SOURCE",
         "title": "Strong growth", "currencies": ["USD"]},
    ], now=now)
    assert not result["available"]
    assert result["articles_stale_or_undated"] == 2


def test_future_naive_and_invalid_impact_articles_are_excluded():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = analyze_news([
        {"id": "future-1", "source": "TEST_SOURCE",
         "title": "Strong growth", "currencies": ["USD"],
         "published_at": now + timedelta(minutes=1), "impact": "high"},
        {"id": "naive-1", "source": "TEST_SOURCE",
         "title": "Strong growth", "currencies": ["USD"],
         "published_at": datetime(2026, 1, 1), "impact": "high"},
        {"id": "impact-1", "source": "TEST_SOURCE",
         "title": "Strong growth", "currencies": ["USD"],
         "published_at": now, "impact": "unknown"},
        {"id": "currency-1", "source": "TEST_SOURCE",
         "title": "Strong growth", "currencies": "USD",
         "published_at": now, "impact": "high"},
    ], now=now)
    assert not result["available"]
    assert result["articles_stale_or_undated"] == 2
    assert result["articles_invalid"] == 2


def test_news_age_policy_rejects_invalid_values_and_naive_now():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for value in (0, -1, float("nan"), float("inf"), True):
        try:
            analyze_news([], now=now, max_age_hours=value)
            assert False, f"invalid age policy accepted: {value}"
        except ValueError:
            pass
    try:
        analyze_news([], now=datetime(2026, 1, 1))
        assert False, "naive now must be rejected"
    except ValueError as exc:
        assert "timezone-aware" in str(exc)


def test_duplicate_news_identity_is_counted_once():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    article = {"id": "wire-1", "source": "Desk", "url": "https://example.test/a",
        "title": "Strong growth", "summary": "Growth beats expectations",
        "currencies": ["USD"], "published_at": now, "impact": "high"}
    result = analyze_news([article, dict(article)], now=now)
    assert result["articles_used"] == 1
    assert result["articles_duplicate"] == 1
    assert result["articles_identity_conflicts"] == 0


def test_conflicting_news_payload_with_same_identity_quarantines_all_variants():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    first = {"id": "wire-2", "source": "Desk", "url": "https://example.test/b",
        "title": "Strong growth", "currencies": ["USD"],
        "published_at": now, "impact": "high"}
    conflict = dict(first, title="Crisis and recession")
    for articles in ([first, conflict], [conflict, first], [first, dict(first), conflict]):
        result = analyze_news(articles, now=now)
        assert result["articles_used"] == 0
        assert result["available"] is False
        assert result["articles_duplicate"] == (1 if len(articles) == 3 else 0)
        assert result["articles_identity_conflicts"] == 1
        assert result["articles_invalid"] == len(articles)


def test_missing_source_or_stable_identity_is_quarantined():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    first = {"id": "wire-shared", "title": "Strong growth",
        "currencies": ["USD"], "published_at": now, "impact": "high"}
    second = dict(first, title="Weak decline")
    third = {"source": "Desk", "title": "Growth", "currencies": ["USD"],
        "published_at": now, "impact": "high"}
    result = analyze_news([first, second, third], now=now)
    assert result["articles_used"] == 0
    assert result["articles_identity_conflicts"] == 0
    assert result["articles_invalid"] == 3
    assert result["available"] is False


def test_duplicate_detection_is_scoped_to_source_identity():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    first = {"id": "wire-3", "source": "Desk A", "title": "Strong growth",
        "currencies": ["USD"], "published_at": now, "impact": "high"}
    second = dict(first, source="Desk B", title="Weak decline")
    result = analyze_news([first, second], now=now)
    assert result["articles_used"] == 2
    assert result["articles_identity_conflicts"] == 0


def test_non_mapping_news_record_is_counted_invalid():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = analyze_news([None], now=now)
    assert result["articles_invalid"] == 1
    assert result["articles_used"] == 0


def test_unknown_currency_is_ignored():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = analyze_news([{"title": "Strong growth", "currencies": ["ABC"],
                            "published_at": now}], now=now)
    assert not result["available"]



def test_multilingual_sentiment_baseline():
    assert score_article("رشد و افزایش تقویت بازار") > 0
    assert score_article("کاهش و ضعف و بحران") < 0
    assert score_article("ارتفاع ونمو إيجابي") > 0
    assert score_article("تراجع وضعف وأزمة") < 0
    assert score_article("güçlü büyüme ve yükseliş") > 0
    assert score_article("düşüş ve enflasyon riski") < 0


def test_localized_news_article_contract_and_explicit_fallback():
    from news_schema import article_for_locale, validate_news_article

    article = {
        "id": "sample-1",
        "source": "Verified News Desk",
        "url": "https://example.com/story",
        "published_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "category": "macro",
        "impact": "high",
        "sentiment": "negative",
        "currencies": ["USD", "XAU"],
        "title": {"fa": "عنوان فارسی", "en": "English headline"},
        "summary": {"fa": "خلاصه فارسی", "en": "English summary"},
        "analysis": {"fa": "تحلیل فارسی", "en": "English analysis"},
    }
    normalized = validate_news_article(article)
    assert normalized["currencies"] == ["USD", "XAU"]
    view = article_for_locale(normalized, "tr")
    assert view["title"] == "English headline"
    assert view["content_locale"] == "en"
    assert view["translation_fallback"] is True


def test_news_contract_rejects_missing_locale_content():
    from news_schema import validate_news_article

    article = {
        "id": "sample-2", "source": "Desk", "url": "https://example.com/story",
        "published_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "title": {"fa": "عنوان"}, "summary": {"fa": "خلاصه"},
        "analysis": {},
    }
    try:
        validate_news_article(article)
        assert False, "missing localized analysis must be rejected"
    except ValueError:
        pass



def test_news_contract_rejects_naive_timestamps_and_unknown_categories():
    from news_schema import validate_news_article

    article = {
        "id": "sample-3", "source": "Desk", "url": "https://example.com/story",
        "published_at": datetime(2026, 1, 1),
        "category": "rumor",
        "title": {"fa": "عنوان"}, "summary": {"fa": "خلاصه"},
        "analysis": {"fa": "تحلیل"},
    }
    try:
        validate_news_article(article)
        assert False, "naive timestamp must be rejected"
    except ValueError as exc:
        assert "timezone-aware" in str(exc)


def test_news_contract_rejects_malformed_or_credential_bearing_urls():
    from news_schema import validate_news_article

    base = {
        "id": "sample-url", "source": "Desk",
        "published_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "category": "macro", "impact": "medium", "sentiment": "neutral",
        "currencies": ["USD"],
        "title": {"fa": "عنوان"}, "summary": {"fa": "خلاصه"},
        "analysis": {"fa": "تحلیل"},
    }
    for url in ("https://", "https:///missing-host", "https://user:pass@example.com/story", "https://example.com:bad/story", "https://example.com:65536/story", "http://example.com/story"):
        try:
            validate_news_article(dict(base, url=url))
            assert False, f"invalid URL accepted: {url}"
        except ValueError as exc:
            assert "https url" in str(exc)


def test_news_contract_rejects_non_text_currency_identifiers():
    from news_schema import validate_news_article

    article = {
        "id": "sample-currency", "source": "Desk", "url": "https://example.com/story",
        "published_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "category": "macro", "impact": "medium", "sentiment": "neutral",
        "currencies": ["USD", 7],
        "title": {"fa": "عنوان"}, "summary": {"fa": "خلاصه"},
        "analysis": {"fa": "تحلیل"},
    }
    try:
        validate_news_article(article)
        assert False, "non-text currency identifier accepted"
    except ValueError as exc:
        assert "non-empty text codes" in str(exc)
