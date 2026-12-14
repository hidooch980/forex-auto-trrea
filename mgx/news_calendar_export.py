"""Write MQL5/Files/MGX/news_calendar.csv for the MGX EA news_window voter.

The EA reads this file only when the MT5 terminal economic calendar returns no
data. The EA never touches the network; this script is the only producer.

Source (documented, public, no key): the Forex Factory weekly calendar export
served by faireconomy.media (DEFAULT_URL below). It lists the current week's
events with "title", "country" (currency code), "date" (ISO 8601 with a UTC
offset) and "impact" ("High", "Medium", "Low", "Holiday"). The feed is
rate-limited (HTTP 429 on bursts), so run this at most once or twice a day,
e.g. from Windows Task Scheduler. --input reads a saved copy instead.

File format (strict; the EA rejects the whole file on any deviation):

    # mgx_news_calendar v1 generated_utc=YYYY-MM-DD HH:MM source=<name>
    time_utc,currency,impact,title
    YYYY-MM-DD HH:MM,USD,HIGH,<title: ASCII, no commas, 1..120 chars>

impact is HIGH, MEDIUM or LOW. A file older than 8 days counts as no data.
Shadow-only: the voter result never places, closes or changes an order.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
SOURCE_NAME = "forexfactory_weekly_json"
MAGIC = "# mgx_news_calendar v1 generated_utc="
HEADER = "time_utc,currency,impact,title"
MAX_AGE = timedelta(days=8)
MAX_ROWS = 2000
IMPACTS = {"high": "HIGH", "medium": "MEDIUM", "low": "LOW"}
_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
_CCY_RE = re.compile(r"^[A-Z]{3}$")
_SOURCE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


@dataclass(frozen=True)
class NewsEvent:
    time_utc: datetime
    currency: str
    impact: str
    title: str


def _clean_title(title: str) -> str:
    text = "".join(ch if 32 <= ord(ch) < 127 else " " for ch in str(title))
    text = re.sub(r"\s+", " ", text.replace(",", " ")).strip()
    return text[:120]


def parse_feed(payload: object, currencies: set[str], min_impact: str = "MEDIUM") -> list[NewsEvent]:
    """Parse the weekly JSON export. Rows with unknown impact or bad dates are skipped."""
    if not isinstance(payload, list):
        raise ValueError("feed is not a JSON list")
    rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
    events: list[NewsEvent] = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        impact = IMPACTS.get(str(row.get("impact", "")).strip().lower())
        currency = str(row.get("country", "")).strip().upper()
        title = _clean_title(row.get("title", ""))
        if impact is None or rank[impact] < rank[min_impact] or currency not in currencies or not title:
            continue
        try:
            when = datetime.fromisoformat(str(row.get("date", "")))
        except ValueError:
            continue
        if when.tzinfo is None:
            continue  # never guess a timezone
        when = when.astimezone(timezone.utc).replace(second=0, microsecond=0)
        events.append(NewsEvent(when, currency, impact, title))
    events.sort(key=lambda e: (e.time_utc, e.currency, e.title))
    return events


def render(events: list[NewsEvent], generated_utc: datetime, source: str = SOURCE_NAME) -> str:
    if not _SOURCE_RE.match(source):
        raise ValueError("bad source name")
    if len(events) > MAX_ROWS:
        raise ValueError("too many rows")
    lines = [MAGIC + generated_utc.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M") + " source=" + source, HEADER]
    for e in events:
        lines.append("%s,%s,%s,%s" % (e.time_utc.strftime("%Y-%m-%d %H:%M"), e.currency, e.impact, e.title))
    return "\r\n".join(lines) + "\r\n"


@dataclass(frozen=True)
class Verdict:
    ok: bool
    why: str
    high: bool = False
    medium: bool = False


def _parse_time(text: str) -> datetime | None:
    if not _TIME_RE.match(text):
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def evaluate(text: str, now_utc: datetime) -> Verdict:
    """Mirror of the EA's MGXVDataNewsFile rules (validation + USD window)."""
    lines = text.replace("\r\n", "\n").split("\n")
    first = lines[0] if lines else ""
    if not first.startswith(MAGIC):
        return Verdict(False, "BAD_MAGIC")
    rest = first[len(MAGIC):]
    generated = _parse_time(rest[:16])
    if len(rest) <= 24 or rest.find(" source=") != 16 or generated is None:
        return Verdict(False, "BAD_GENERATED_UTC")
    if generated > now_utc + timedelta(hours=1):
        return Verdict(False, "GENERATED_IN_FUTURE")
    if now_utc - generated > MAX_AGE:
        return Verdict(False, "STALE")
    if len(lines) < 2 or lines[1] != HEADER:
        return Verdict(False, "BAD_HEADER")
    high = medium = False
    rows = 0
    for line in lines[2:]:
        if line == "":
            continue
        rows += 1
        if rows > MAX_ROWS:
            return Verdict(False, "TOO_MANY_ROWS")
        fields = line.split(",")
        when = _parse_time(fields[0]) if len(fields) == 4 else None
        if when is None or not _CCY_RE.match(fields[1]) or fields[2] not in ("HIGH", "MEDIUM", "LOW") \
                or not 1 <= len(fields[3]) <= 120:
            return Verdict(False, "BAD_ROW_%d" % rows)
        if fields[1] != "USD":
            continue
        dt = (now_utc - when).total_seconds()
        if fields[2] == "HIGH" and -3600 <= dt <= 1800:
            high = True
        if fields[2] == "MEDIUM" and -900 <= dt <= 900:
            medium = True
    return Verdict(True, "OK_ROWS_%d" % rows, high, medium)


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".news_calendar.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="ascii", newline="") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def fetch(url: str, timeout: float = 20.0) -> object:
    if not url.startswith("https://"):
        raise ValueError("only https sources are allowed")
    req = urllib.request.Request(url, headers={"User-Agent": "mgx-news-calendar-export/1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (https enforced above)
        return json.loads(resp.read().decode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--output", required=True, type=Path,
                    help=r"e.g. %%APPDATA%%\MetaQuotes\Terminal\<id>\MQL5\Files\MGX\news_calendar.csv")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--input", type=Path, help="saved copy of the weekly JSON export")
    src.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--currencies", default="USD")
    ap.add_argument("--min-impact", default="MEDIUM", choices=["LOW", "MEDIUM", "HIGH"])
    args = ap.parse_args(argv)
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8")) if args.input else fetch(args.url)
        events = parse_feed(payload, {c.strip().upper() for c in args.currencies.split(",") if c.strip()},
                            args.min_impact)
    except Exception as exc:  # keep the previous file; the EA ages it out after 8 days
        print("news_calendar_export: source failed, file left unchanged: %s" % exc, file=sys.stderr)
        return 2
    now = datetime.now(timezone.utc)
    text = render(events, now)
    verdict = evaluate(text, now)
    if not verdict.ok:
        print("news_calendar_export: self-check failed: %s" % verdict.why, file=sys.stderr)
        return 3
    write_atomic(args.output, text)
    print("news_calendar_export: wrote %d events to %s" % (len(events), args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
