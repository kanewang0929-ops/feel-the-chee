#!/usr/bin/env python3
"""Synchronize the complete available Super Lotto (大乐透) draw archive."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, time as clock_time, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

OFFICIAL_API_URL = "https://webapi.sporttery.cn/gateway/lottery/getHistoryPageListV1.qry"
MIRROR_URL = "https://raw.githubusercontent.com/yangxb919/lottery-data/main/data/dlt.json"
OUTPUT = Path(__file__).resolve().parents[1] / "data" / "draws.json"
PROVINCIAL_URLS = ("https://api.js-lottery.com/wfzq/dlt/data", "https://www.js-lottery.com/wfzq/dlt/data")
RECOVERIES = OUTPUT.with_name("verified-draw-recoveries.json")
ZONE = ZoneInfo("Asia/Shanghai")
RESULT_GRACE_HOUR = 22
RESULT_GRACE_MINUTE = 30
PAGE_SIZE = 100
MAX_PAGES = 100
HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.lottery.gov.cn/",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
    ),
}


def fetch_json(url: str, attempts: int = 4) -> object:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=45) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(attempt * 3)
    raise RuntimeError(f"Failed to fetch {url}: {last_error}")


def normalize_numbers(values: object, expected: int, upper: int) -> list[int] | None:
    if isinstance(values, str):
        parts = values.split()
    elif isinstance(values, list):
        parts = values
    else:
        return None

    try:
        numbers = [int(value) for value in parts]
    except (TypeError, ValueError):
        return None

    if len(numbers) != expected or len(set(numbers)) != expected:
        return None
    if not all(1 <= number <= upper for number in numbers):
        return None
    return sorted(numbers)


def build_record(
    issue: object,
    draw_date: object,
    front_values: object,
    back_values: object,
    source: str,
    sales: object = None,
    pool: object = None,
) -> dict | None:
    issue_text = str(issue or "").strip()
    date_text = str(draw_date or "").strip()[:10].replace("/", "-")
    front = normalize_numbers(front_values, 5, 35)
    back = normalize_numbers(back_values, 2, 12)

    try:
        valid_date = date.fromisoformat(date_text).isoformat() == date_text
    except ValueError:
        valid_date = False
    if not re.fullmatch(r"[0-9]{5}", issue_text) or not valid_date or front is None or back is None:
        return None

    return {
        "issue": issue_text,
        "date": date_text,
        "front": " ".join(f"{number:02d}" for number in front),
        "back": " ".join(f"{number:02d}" for number in back),
        "status": "已同步",
        "source": source,
        "sales": sales,
        "pool": pool,
    }


def fetch_official() -> dict[str, dict]:
    records_by_issue: dict[str, dict] = {}
    total_hint: int | None = None

    for page_no in range(1, MAX_PAGES + 1):
        params = {
            "gameNo": "85",
            "provinceId": "0",
            "pageSize": str(PAGE_SIZE),
            "isVerify": "1",
            "pageNo": str(page_no),
        }
        payload = fetch_json(f"{OFFICIAL_API_URL}?{urllib.parse.urlencode(params)}")
        if not isinstance(payload, dict):
            raise RuntimeError("Official API returned a non-object response")

        value = payload.get("value") or {}
        records = value.get("list") or []

        if total_hint is None:
            for key in ("total", "totalCount", "recordCount"):
                try:
                    if value.get(key) is not None:
                        total_hint = int(value[key])
                        break
                except (TypeError, ValueError):
                    pass

        if not records:
            break

        before = len(records_by_issue)
        for source_record in records:
            result = str(source_record.get("lotteryDrawResult", "")).strip().split()
            record = build_record(
                source_record.get("lotteryDrawNum"),
                source_record.get("lotteryDrawTime"),
                result[:5],
                result[5:7],
                "中国体育彩票官方接口",
                source_record.get("lotterySaleAmount"),
                source_record.get("poolBalanceAfterdraw"),
            )
            if record:
                records_by_issue[record["issue"]] = record

        added = len(records_by_issue) - before
        print(
            f"official page={page_no} received={len(records)} "
            f"added={added} total={len(records_by_issue)}"
        )

        if total_hint and len(records_by_issue) >= total_hint:
            break
        if len(records) < PAGE_SIZE or added == 0:
            break
        time.sleep(0.35)

    return records_by_issue


def fetch_mirror() -> dict[str, dict]:
    payload = fetch_json(MIRROR_URL)
    if not isinstance(payload, list):
        raise RuntimeError("Mirror returned a non-list response")

    records_by_issue: dict[str, dict] = {}
    for source_record in payload:
        record = build_record(
            source_record.get("issue"),
            source_record.get("date"),
            source_record.get("front"),
            source_record.get("back"),
            str(source_record.get("source") or "500.com"),
        )
        if record:
            records_by_issue[record["issue"]] = record

    print(f"mirror received={len(payload)} valid={len(records_by_issue)}")
    return records_by_issue


def read_existing() -> dict[str, dict]:
    if not OUTPUT.exists():
        return {}
    try:
        payload = json.loads(OUTPUT.read_text(encoding="utf-8"))
        rows = payload if isinstance(payload, list) else payload.get("draws", [])
        records: dict[str, dict] = {}
        for source_record in rows:
            record = build_record(
                source_record.get("issue"),
                source_record.get("date"),
                source_record.get("front"),
                source_record.get("back"),
                str(source_record.get("source") or "历史数据库"),
                source_record.get("sales"),
                source_record.get("pool"),
            )
            if record:
                records[record["issue"]] = source_record
        return records
    except (OSError, json.JSONDecodeError):
        return {}



class ResultsTable(HTMLParser):
    """Extract actual table cells, not arbitrary numbers from page text."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
            self.cell = None
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.row is not None and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
            self.cell = None


def parse_provincial(html: str, url: str) -> dict[str, dict]:
    parser = ResultsTable()
    parser.feed(html)
    rows = {}
    in_results = False
    for cells in parser.rows:
        if len(cells) >= 3 and cells[:3] == ["发布日期", "期号", "开奖号码"]:
            in_results = True
            continue
        if not in_results:
            continue
        if len(cells) < 3 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cells[0]) or not re.fullmatch(r"\d{5}", cells[1]):
            # Do not parse unrelated tables after the result table.
            if rows:
                break
            continue
        numbers = cells[2].split()
        if len(numbers) != 7 or not all(re.fullmatch(r"\d{1,2}", n) for n in numbers):
            raise ValueError(f"Malformed provincial results row: {cells[1]}")
        record = build_record(cells[1], cells[0], numbers[:5], numbers[5:],
                              "江苏省体育彩票管理中心")
        if record is None:
            raise ValueError(f"Invalid provincial result: {cells[1]}")
        record["sourceUrl"] = url
        if record["issue"] in rows and fingerprint(rows[record["issue"]]) != fingerprint(record):
            raise ValueError("Conflicting provincial result rows")
        rows[record["issue"]] = record
    if not rows:
        raise ValueError("No recognizable official provincial results table")
    return rows


def fetch_provincial(url: str) -> dict[str, dict]:
    request = urllib.request.Request(url, headers={**HEADERS, "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=25) as response:
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("Provincial results page exceeded size limit")
        charset = response.headers.get_content_charset() or "utf-8"
        return parse_provincial(raw.decode(charset), url)


def fingerprint(row: dict) -> tuple:
    normalized = build_record(row["issue"], row["date"], row["front"], row["back"], "")
    if normalized is None:
        raise ValueError("Invalid archive result")
    return normalized["date"], normalized["front"], normalized["back"]


def next_issue(row: dict, day: date) -> str:
    sequence = int(row["issue"][2:]) + 1 if int(row["issue"][:2]) == day.year % 100 else 1
    return f"{day.year % 100:02d}{sequence:03d}"


def next_regular_date(row: dict) -> date:
    day = date.fromisoformat(row["date"]) + timedelta(days=1)
    while day.weekday() not in (0, 2, 5):
        day += timedelta(days=1)
    return day


def due(row: dict, now: datetime) -> bool:
    day = next_regular_date(row)
    return now >= datetime.combine(day, clock_time(RESULT_GRACE_HOUR, RESULT_GRACE_MINUTE), tzinfo=ZONE)


def recovery_records() -> dict[str, dict]:
    """Reviewed, source-linked facts only; never infer or synthesize missing draws."""
    if not RECOVERIES.exists():
        return {}
    payload = json.loads(RECOVERIES.read_text(encoding="utf-8"))
    if payload.get("schemaVersion") != 1 or not isinstance(payload.get("draws"), list):
        raise ValueError("Unrecognized reviewed recovery file")
    result = {}
    for entry in payload["draws"]:
        sources = entry["sources"]
        if (not isinstance(sources, list) or len(sources) < 2
                or not any(urllib.parse.urlparse(url).hostname in ("api.js-lottery.com", "www.js-lottery.com", "www.lottery.gov.cn")
                           for url in sources)):
            raise ValueError("Reviewed recovery requires an official source and corroboration")
        record = build_record(entry["issue"], entry["date"], entry["front"], entry["back"],
                              "已核验官方开奖公告")
        if record is None or record["issue"] in result:
            raise ValueError("Invalid or duplicate reviewed recovery")
        record["sourceUrls"] = sources
        result[record["issue"]] = record
    return result


def merge_recent(existing: dict[str, dict], sources: list[tuple[str, dict, bool]], now: datetime) -> tuple[dict, list[str], list[str]]:
    """Append only contiguous, independently verified or official new results.

    Never revise sealed archive rows. A mirror alone cannot advance the archive;
    conflicts on new results or the latest archived issue prevent appending.
    """
    combined = dict(existing)
    candidates = {}
    warnings = []
    blocking = []
    boundary = max(existing.values(), key=lambda row: row["date"])
    for name, records, trusted in sources:
        conflicts = []
        for issue, row in records.items():
            if issue in existing:
                if fingerprint(existing[issue]) != fingerprint(row):
                    conflicts.append(issue)
                    if issue == boundary["issue"]:
                        blocking.append(f"{name}: conflict on latest archived issue {issue}")
                continue
            if row["date"] <= boundary["date"]:
                # Do not insert old history underneath existing sealed prefixes.
                continue
            candidates.setdefault(issue, []).append((name, row, trusted))
        if conflicts:
            warnings.append(f"{name}: {len(conflicts)} archived result conflict(s); unchanged ({', '.join(conflicts[:5])})")
    if blocking:
        return combined, warnings, blocking
    while candidates:
        latest = max(combined.values(), key=lambda row: row["date"])
        eligible = sorted(candidates.items(), key=lambda item: min(row["date"] for _, row, _ in item[1]))
        issue, observations = eligible[0]
        fingerprints = {fingerprint(row) for _, row, _ in observations}
        if len(fingerprints) != 1:
            blocking.append(f"Sources disagree on new issue {issue}")
            break
        trusted = [(name, row) for name, row, is_trusted in observations if is_trusted]
        if not trusted:
            blocking.append(f"Issue {issue} is present only in an unverified mirror")
            break
        name, row = trusted[0]
        day = date.fromisoformat(row["date"])
        if (day <= date.fromisoformat(latest["date"]) or day.weekday() not in (0, 2, 5)
                or issue != next_issue(latest, day)):
            blocking.append(f"Noncontiguous or invalid next issue {issue} ({row['date']})")
            break
        # A future or not-yet-drawn issue is not admissible.
        if now < datetime.combine(day, clock_time(21, 25), tzinfo=ZONE):
            blocking.append(f"Result for {issue} precedes scheduled draw time")
            break
        combined[issue] = row
        candidates.pop(issue)
        print(f"Accepted new issue {issue} from {name}")
    return combined, warnings, blocking


def main() -> None:
    now = datetime.now(ZONE)
    existing = read_existing()
    if len(existing) < 1000:
        raise RuntimeError("The verified historical archive is missing or incomplete; restore it before synchronization.")
    sources = []
    sources_used = []
    errors = []

    def collect(name, fetch, trusted):
        try:
            rows = fetch()
            if not rows:
                raise ValueError("No valid records returned")
            sources.append((name, rows, trusted))
            sources_used.append(name)
            print(f"{name}: latest {max(rows.values(), key=lambda row: row['date'])['issue']}")
            return rows
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            print(errors[-1])
            return {}

    boundary = max(existing.values(), key=lambda row: row["date"])
    mirror = collect("500.com 全量历史镜像", fetch_mirror, False)
    official = collect("中国体育彩票官方接口", fetch_official, True)
    # Try the provincial public table whenever the official API fails, is
    # behind a due draw, or the mirror reports a draw the official API lacks.
    needs_fallback = (not official or
        (due(boundary, now) and not any(r["date"] > boundary["date"] for r in official.values())) or
        any(r["date"] > boundary["date"] and k not in official for k, r in mirror.items()))
    if needs_fallback:
        for url in PROVINCIAL_URLS:
            rows = collect(url, lambda url=url: fetch_provincial(url), True)
            if any(row["date"] > boundary["date"] for row in rows.values()):
                break
    reviewed = recovery_records()
    if reviewed:
        sources.append(("reviewed official announcement", reviewed, True))
        sources_used.append("reviewed official announcement")
    combined, warnings, blocking = merge_recent(existing, sources, now)
    errors.extend(warnings + blocking)

    draws = sorted(combined.values(), key=lambda item: (item["date"], int(item["issue"])), reverse=True)
    latest = draws[0]
    next_day = next_regular_date(latest)
    overdue = due(latest, now)
    health = {"status": "blocked" if blocking else "overdue" if overdue else "current",
              "latestIssue": latest["issue"], "latestDate": latest["date"],
              "expectedNextIssue": next_issue(latest, next_day),
              "expectedNextDate": next_day.isoformat(),
              "checkedAt": now.isoformat(timespec="seconds"),
              "addedDraws": len(combined) - len(existing),
              "sourceErrors": errors, "blockingReasons": blocking,
              "scheduleNote": "Regular Mon/Wed/Sat schedule; holidays may require verified review."}
    payload = {
        "meta": {"game": "超级大乐透", "gameNo": "85", "total": len(draws),
                 "latestIssue": latest["issue"], "latestDate": latest["date"],
                 "earliestIssue": draws[-1]["issue"], "earliestDate": draws[-1]["date"],
                 "syncedAt": now.isoformat(timespec="seconds"),
                 "source": " + ".join(sources_used), "sourceUrls": [OFFICIAL_API_URL, MIRROR_URL, *PROVINCIAL_URLS],
                 "warnings": errors, "syncHealth": health},
        "draws": draws,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temp = OUTPUT.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, OUTPUT)
    print(f"Saved {len(draws)} draws; latest {latest['issue']} ({latest['date']}); sync health {health['status']}")


if __name__ == "__main__":
    main()
