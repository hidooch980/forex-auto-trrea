"""Explainable news sentiment features; no network access or order execution."""
from datetime import datetime, timezone
from math import isfinite
import hashlib
import json
import re

POSITIVE = {
    "beats", "beat", "growth", "surge", "rises", "rise", "strong", "hawkish",
    "upgrade", "optimistic", "recovery", "profit",
    # Persian
    "رشد", "افزایش", "تقویت", "صعود", "مثبت", "بهبود", "رونق", "پیروزی",
    # Arabic
    "نمو", "ارتفاع", "تعزيز", "صعود", "إيجابي", "تحسن", "انتعاش",
    # Turkish
    "büyüme", "artış", "yükseliş", "güçlü", "olumlu", "iyileşme", "kâr",
}
NEGATIVE = {
    "misses", "miss", "decline", "falls", "fall", "weak", "dovish",
    "downgrade", "recession", "crisis", "inflation", "cuts", "cut",
    "risk", "loss",
    # Persian
    "کاهش", "ضعف", "ریزش", "منفی", "بحران", "رکود", "تورم", "زیان",
    # Arabic
    "انخفاض", "تراجع", "ضعف", "سلبي", "أزمة", "ركود", "تضخم", "خسارة",
    # Turkish
    "düşüş", "gerileme", "zayıf", "olumsuz", "kriz", "durgunluk",
    "enflasyon", "kayıp", "risk",
}
CURRENCIES = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "XAU"}


def _normalize_token(value):
    token = value.lower().replace("ı", "i").replace("ş", "s").replace("ğ", "g")
    token = token.replace("ü", "u").replace("ö", "o").replace("ç", "c")
    token = token.replace("ي", "ی").replace("ى", "ی").replace("ك", "ک")
    token = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", token)
    return token


_POSITIVE_NORMALIZED = {_normalize_token(word) for word in POSITIVE}
_NEGATIVE_NORMALIZED = {_normalize_token(word) for word in NEGATIVE}


def score_article(title, summary="", language="auto"):
    """Multilingual transparent baseline score in [-1, 1], not trained NLP."""
    words = re.findall(r"[\w']+", _normalize_token(f"{title} {summary}"))
    positive = sum(word in _POSITIVE_NORMALIZED for word in words)
    negative = sum(word in _NEGATIVE_NORMALIZED for word in words)
    return 0.0 if positive + negative == 0 else (positive - negative) / (positive + negative)



def analyze_news(articles, now=None, max_age_hours=24):
    """Aggregate articles: title, summary, currencies, published_at, impact, source."""
    if (isinstance(max_age_hours, bool)
            or not isinstance(max_age_hours, (int, float))
            or not isfinite(max_age_hours) or max_age_hours <= 0):
        raise ValueError("max_age_hours_must_be_positive_finite_number")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    now = now.astimezone(timezone.utc)
    totals, weights = {}, {}
    used = stale = invalid = duplicates = identity_conflicts = 0

    # Resolve identity conflicts before scoring any article. If one source-scoped
    # identity maps to multiple payloads, quarantine every variant in that group;
    # input order must never decide which conflicting story influences sentiment.
    identity_groups = {}
    unkeyed_articles = []
    try:
        input_articles = iter(articles)
    except TypeError as exc:
        raise ValueError("articles_must_be_iterable") from exc
    for item in input_articles:
        if not isinstance(item, dict):
            invalid += 1
            continue
        source = item.get("source")
        article_id = item.get("id")
        article_url = item.get("url")
        identity_value = article_id if isinstance(article_id, str) and article_id.strip() else (
            article_url if isinstance(article_url, str) and article_url.strip() else None
        )
        # A stable source namespace is required. Missing/invalid source identity
        # means the row can still be analyzed, but it cannot deduplicate peers.
        if identity_value is None or not isinstance(source, str) or not source.strip():
            unkeyed_articles.append(item)
            continue
        identity_kind = "id" if isinstance(article_id, str) and article_id.strip() else "url"
        identity = (source.strip().casefold(), identity_kind, identity_value.strip())
        published_value = item.get("published_at")
        fingerprint_payload = {
            "title": item.get("title", ""),
            "summary": item.get("summary", ""),
            "published_at": published_value.isoformat() if isinstance(published_value, datetime) else str(published_value),
            "currencies": sorted(str(x).strip().upper() for x in item.get("currencies", [])
                                 if isinstance(x, str) and x.strip())
                if isinstance(item.get("currencies", []), (list, tuple, set)) else str(item.get("currencies")),
            "impact": str(item.get("impact", "")).lower(),
        }
        fingerprint = hashlib.sha256(json.dumps(
            fingerprint_payload, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"), default=str, allow_nan=False
        ).encode("utf-8")).hexdigest()
        group = identity_groups.get(identity)
        if group is None:
            identity_groups[identity] = {
                "first": item, "fingerprint": fingerprint,
                "count": 1, "conflicted": False,
            }
        else:
            group["count"] += 1
            if group["fingerprint"] == fingerprint:
                duplicates += 1
            else:
                group["conflicted"] = True

    # Articles without a stable source-scoped identity cannot be safely
    # deduplicated or audited. Exclude them rather than allowing repeated
    # unkeyed rows to influence sentiment.
    invalid += len(unkeyed_articles)
    prepared_articles = []
    for identity, group in identity_groups.items():
        if group["conflicted"]:
            identity_conflicts += 1
            invalid += group["count"]
            continue
        prepared_articles.append((group["first"], identity))

    for item, _identity in prepared_articles:
        published = item.get("published_at")
        if not isinstance(published, datetime) or published.tzinfo is None or published.utcoffset() is None:
            stale += 1
            continue
        age = (now - published.astimezone(timezone.utc)).total_seconds() / 3600
        if age < 0 or age > max_age_hours:
            stale += 1
            continue
        currency_values = item.get("currencies")
        if (not isinstance(currency_values, (list, tuple, set))
                or any(not isinstance(value, str) for value in currency_values)):
            invalid += 1
            continue
        currencies = {value.strip().upper() for value in currency_values} & CURRENCIES
        if not currencies:
            continue
        impact = str(item.get("impact", "")).lower()
        impact_weight = {"high": 2.0, "medium": 1.0, "low": 0.5}.get(impact)
        if impact_weight is None:
            invalid += 1
            continue
        weight = impact_weight * max(0.1, 1.0 - max(0.0, age) / max_age_hours)
        score = score_article(item.get("title", ""), item.get("summary", ""))
        used += 1
        for currency in currencies:
            totals[currency] = totals.get(currency, 0.0) + score * weight
            weights[currency] = weights.get(currency, 0.0) + weight
    values = {c: round(totals[c] / weights[c], 4) for c in sorted(totals) if weights[c]}
    return {"sentiment_by_currency": values, "articles_used": used,
            "articles_stale_or_undated": stale, "articles_invalid": invalid,
            "articles_duplicate": duplicates,
            "articles_identity_conflicts": identity_conflicts,
            "available": bool(values),
            "as_of": now.isoformat(),
            "disclaimer": "Lexicon baseline only; validate sources and model quality."}


def pair_sentiment(result, symbol):
    """Return base-minus-quote sentiment; XAUUSD treats gold as base."""
    symbol = symbol.upper()
    if len(symbol) < 6:
        return 0.0
    base = "XAU" if symbol.startswith("XAU") else symbol[:3]
    quote = symbol[3:6]
    values = result.get("sentiment_by_currency", {})
    return round(float(values.get(base, 0.0)) - float(values.get(quote, 0.0)), 4)
