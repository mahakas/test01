#!/usr/bin/env python3
"""Refresh metadata for every URL in the existing curriculum catalog.

Safety/retention rules:
- Recheck robots.txt for each source/redirect origin before fetching it.
- Do not follow a redirect until the destination origin's robots policy passes.
- Request PDFs/media/office files with HEAD only; never download binary bodies.
- For HTML/text, parse descriptive head metadata only; do not save page text/HTML.
- Do not retry 403/429 or attempt to evade access controls.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from requests.exceptions import RequestException

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent
INPUT = RESULTS / "url_manifest.jsonl"
OUTPUT = HERE
USER_AGENT = "CueCurriculumCatalogResearch/1.1 (+public metadata extraction; contact via source site)"
MAX_METADATA_BYTES = 512_000
MAX_REDIRECTS = 5
PER_ORIGIN_DELAY = 1.0
WORKERS = 4
BINARY_SUFFIXES = (
    ".pdf", ".zip", ".rar", ".7z", ".mp4", ".webm", ".mp3", ".wav",
    ".swf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".ppt",
    ".pptx", ".doc", ".docx", ".xls", ".xlsx",
)

_policy_cache: dict[str, dict] = {}
_policy_cache_lock = threading.Lock()
_origin_locks: dict[str, threading.Lock] = {}
_origin_locks_lock = threading.Lock()
_last_request: dict[str, float] = {}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def origin_of(url: str) -> str:
    parsed = urlsplit(url)
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def origin_lock(origin: str) -> threading.Lock:
    with _origin_locks_lock:
        return _origin_locks.setdefault(origin, threading.Lock())


def get_policy(origin: str) -> dict:
    with _policy_cache_lock:
        if origin in _policy_cache:
            return _policy_cache[origin]
        robots_url = origin.rstrip("/") + "/robots.txt"
        record = {
            "origin": origin,
            "robots_url": robots_url,
            "checked_at": utc_now(),
            "http_status": None,
            "allowed": False,
            "crawl_delay_seconds": None,
            "note": "",
            "_parser": None,
        }
        try:
            response = requests.get(
                robots_url,
                headers={"User-Agent": USER_AGENT, "Accept": "text/plain,*/*;q=0.1"},
                timeout=(8, 20),
                allow_redirects=False,
                stream=True,
            )
            record["http_status"] = response.status_code
            if response.status_code in (404, 410):
                from urllib.robotparser import RobotFileParser
                parser = RobotFileParser()
                parser.set_url(robots_url)
                parser.parse([])
                record.update(allowed=True, _parser=parser, note="robots.txt not published (404/410).")
            elif response.status_code == 200:
                raw = response.raw.read(512_000, decode_content=True)
                text = raw.decode(response.encoding or "utf-8", errors="replace")
                from urllib.robotparser import RobotFileParser
                parser = RobotFileParser()
                parser.set_url(robots_url)
                parser.parse(text.splitlines())
                delay = parser.crawl_delay(USER_AGENT) or parser.crawl_delay("*")
                record.update(
                    allowed=True,
                    _parser=parser,
                    crawl_delay_seconds=delay,
                    note="Published robots.txt parsed; per-URL rules are applied.",
                )
            else:
                record["note"] = "Robots response was not 200/404/410; origin conservatively skipped."
            response.close()
        except RequestException as exc:
            record["note"] = f"Robots policy could not be verified; origin skipped ({type(exc).__name__})."
        _policy_cache[origin] = record
        return record


def request_with_policy(url: str, method: str, session: requests.Session) -> tuple[requests.Response | None, str | None, str | None]:
    """Request one URL; manually validate every redirect destination's robots policy."""
    current = url
    redirect_chain: list[str] = []
    for hop in range(MAX_REDIRECTS + 1):
        origin = origin_of(current)
        policy = get_policy(origin)
        parser = policy.get("_parser")
        if not policy.get("allowed") or parser is None:
            if hop == 0:
                return None, "robots_unverified", policy.get("note")
            return None, "redirect_target_robots_unverified", policy.get("note")
        if not parser.can_fetch(USER_AGENT, current):
            if hop == 0:
                return None, "robots_disallow", "Path is disallowed by robots.txt."
            return None, "redirect_target_robots_disallow", "Redirect destination is disallowed by robots.txt."

        delay = max(PER_ORIGIN_DELAY, float(policy.get("crawl_delay_seconds") or 0))
        lock = origin_lock(origin)
        with lock:
            wait = delay - (time.monotonic() - _last_request.get(origin, 0.0))
            if wait > 0:
                time.sleep(wait)
            _last_request[origin] = time.monotonic()
            try:
                response = session.request(
                    method,
                    current,
                    timeout=(8, 30),
                    allow_redirects=False,
                    stream=True,
                )
            except RequestException as exc:
                return None, "request_error", f"{type(exc).__name__}: {str(exc)[:300]}"

        if response.status_code in (301, 302, 303, 307, 308):
            location = response.headers.get("Location", "")
            response.close()
            if not location:
                return None, "redirect_unresolved", "Redirect response omitted Location."
            destination = urljoin(current, location)
            if urlsplit(destination).scheme.lower() not in ("http", "https"):
                return None, "redirect_unresolved", "Non-HTTP redirect was not followed."
            redirect_chain.append(destination)
            current = destination
            continue
        response._catalog_final_url = current  # type: ignore[attr-defined]
        response._catalog_redirect_chain = redirect_chain  # type: ignore[attr-defined]
        return response, None, None
    return None, "redirect_unresolved", f"Redirect limit ({MAX_REDIRECTS}) exceeded."


def metadata_from_html(body: bytes, encoding: str | None, final_url: str) -> dict:
    text = body.decode(encoding or "utf-8", errors="replace")
    soup = BeautifulSoup(text, "lxml")
    head = soup.head or soup

    def meta(*names: str, properties: bool = False, limit: int = 1000) -> str:
        for name in names:
            attr = "property" if properties else "name"
            tag = head.find("meta", attrs={attr: re.compile(rf"^{re.escape(name)}$", re.I)})
            if tag and tag.get("content"):
                return " ".join(tag["content"].split())[:limit]
        return ""

    title_tag = head.find("title")
    title = " ".join(title_tag.get_text(" ", strip=True).split())[:500] if title_tag else ""
    canonical_tag = head.find("link", rel=lambda value: value and "canonical" in value)
    canonical = urljoin(final_url, canonical_tag.get("href", "")) if canonical_tag and canonical_tag.get("href") else ""
    return {
        "page_title": title,
        "meta_description": meta("description", limit=1000),
        "og_title": meta("og:title", properties=True, limit=500),
        "og_description": meta("og:description", properties=True, limit=1000),
        "canonical_url": canonical,
        "published_author_metadata": meta("author", "article:author", properties=True, limit=300),
    }


def fetch_one(item: dict) -> dict:
    url = item["url"]
    parsed = urlsplit(url)
    path = parsed.path.lower()
    binary_candidate = path.endswith(BINARY_SUFFIXES)
    method = "HEAD" if binary_candidate else "GET"
    base = {
        "source_url": url,
        "normalized_url": item.get("normalized_url", ""),
        "catalog_references": item.get("references", []),
        "source_origin": origin_of(url),
        "fetched_at": utc_now(),
        "method": method,
        "resource_kind": "binary_candidate" if binary_candidate else "webpage_or_unknown",
        "terms_status": "not_verified",
        "license_status": "unknown",
        "permission_status": "needs_review",
        "retained_scope": "public_metadata_only",
        "raw_response_saved": False,
        "page_text_saved": False,
        "binary_body_downloaded": False,
    }
    session = requests.Session()
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml,text/plain;q=0.9,*/*;q=0.1",
    })
    response, failure_status, error = request_with_policy(url, method, session)
    if response is None:
        return {**base, "status": failure_status, "error": error}

    headers = response.headers
    final_url = getattr(response, "_catalog_final_url", response.url)
    redirect_chain = getattr(response, "_catalog_redirect_chain", [])
    common = {
        "status": "pending",
        "http_status": response.status_code,
        "final_url": final_url,
        "redirect_chain": redirect_chain,
        "content_type": headers.get("Content-Type", ""),
        "content_length_header": headers.get("Content-Length", ""),
        "last_modified": headers.get("Last-Modified", ""),
        "etag": headers.get("ETag", ""),
        "response_date": headers.get("Date", ""),
        "vary": headers.get("Vary", ""),
    }
    if response.status_code >= 400:
        status = "http_error_429_no_retry" if response.status_code == 429 else ("http_error_403_no_retry" if response.status_code == 403 else "http_error")
        response.close()
        session.close()
        return {**base, **common, "status": status, "error": f"HTTP {response.status_code}; no retry performed."}

    if method == "HEAD":
        response.close()
        session.close()
        return {**base, **common, "status": "head_checked_binary_not_downloaded", "error": "Binary resource metadata checked only; body not downloaded."}

    content_type = headers.get("Content-Type", "").lower()
    text_like = any(token in content_type for token in ("text/html", "application/xhtml+xml", "text/plain", "application/xml", "text/xml"))
    if not text_like:
        response.close()
        session.close()
        return {**base, **common, "status": "non_text_not_read", "error": "Response body not read because Content-Type was not HTML/text."}

    chunks: list[bytes] = []
    byte_count = 0
    truncated = False
    try:
        for chunk in response.iter_content(chunk_size=32_768):
            if not chunk:
                continue
            remaining = MAX_METADATA_BYTES - byte_count
            if remaining <= 0:
                truncated = True
                break
            used = chunk[:remaining]
            chunks.append(used)
            byte_count += len(used)
            if len(chunk) > remaining or byte_count >= MAX_METADATA_BYTES:
                truncated = True
                break
        body = b"".join(chunks)
        digest = hashlib.sha256(body).hexdigest()
        extracted = metadata_from_html(body, response.encoding, final_url)
    except Exception as exc:
        response.close()
        session.close()
        return {**base, **common, "status": "metadata_parse_error", "body_bytes_inspected": byte_count, "body_sha256": hashlib.sha256(b"".join(chunks)).hexdigest(), "error": f"{type(exc).__name__}: {str(exc)[:300]}"}
    response.close()
    session.close()
    return {
        **base,
        **common,
        **extracted,
        "status": "ok_metadata_only",
        "body_bytes_inspected": byte_count,
        "body_sha256": digest,
        "body_hash_scope": "inspected bytes only; body was not retained",
        "inspection_truncated_at_byte_limit": truncated,
        "error": "",
    }


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    items = [json.loads(line) for line in INPUT.read_text(encoding="utf-8").splitlines() if line.strip()]
    # Check every initially referenced origin before scheduling page requests.
    initial_origins = sorted({origin_of(item["url"]) for item in items})
    for origin in initial_origins:
        get_policy(origin)

    results: list[dict | None] = [None] * len(items)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        future_map = {pool.submit(fetch_one, item): i for i, item in enumerate(items)}
        done = 0
        for future in as_completed(future_map):
            i = future_map[future]
            try:
                results[i] = future.result()
            except Exception as exc:
                item = items[i]
                results[i] = {
                    "source_url": item["url"],
                    "normalized_url": item.get("normalized_url", ""),
                    "catalog_references": item.get("references", []),
                    "status": "internal_error",
                    "terms_status": "not_verified",
                    "license_status": "unknown",
                    "permission_status": "needs_review",
                    "retained_scope": "public_metadata_only",
                    "raw_response_saved": False,
                    "page_text_saved": False,
                    "binary_body_downloaded": False,
                    "error": f"{type(exc).__name__}: {str(exc)[:300]}",
                }
            done += 1
            print(f"[{done}/{len(items)}] {results[i].get('status')} {items[i]['url'][:100]}", flush=True)

    complete = [row or {} for row in results]
    with (OUTPUT / "source_metadata.jsonl").open("w", encoding="utf-8") as f:
        for row in complete:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    fields = [
        "source_url", "normalized_url", "source_origin", "status", "http_status", "final_url",
        "content_type", "content_length_header", "last_modified", "etag", "page_title",
        "meta_description", "og_title", "og_description", "canonical_url",
        "published_author_metadata", "terms_status", "license_status", "permission_status",
        "retained_scope", "body_bytes_inspected", "body_sha256", "body_hash_scope",
        "raw_response_saved", "page_text_saved", "binary_body_downloaded", "error",
    ]
    with (OUTPUT / "source_metadata.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in complete:
            copy = dict(row)
            refs = row.get("catalog_references", [])
            copy["source_origin"] = row.get("source_origin") or (origin_of(row["source_url"]) if row.get("source_url") else "")
            copy["error"] = row.get("error", "")
            writer.writerow(copy)

    safe_policies = {}
    for origin, record in sorted(_policy_cache.items()):
        safe_policies[origin] = {key: value for key, value in record.items() if key != "_parser"}
    (OUTPUT / "robots_policies.json").write_text(json.dumps(safe_policies, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    counts = Counter(row.get("status", "unknown") for row in complete)
    domains = Counter(urlsplit(row["source_url"]).netloc.lower() for row in complete if row.get("source_url"))
    errors = [row for row in complete if row.get("status") not in ("ok_metadata_only", "head_checked_binary_not_downloaded")]
    with (OUTPUT / "extraction_errors.jsonl").open("w", encoding="utf-8") as f:
        for row in errors:
            f.write(json.dumps({key: row.get(key) for key in ("source_url", "status", "http_status", "error", "catalog_references")}, ensure_ascii=False) + "\n")

    text = [
        "# گزارش بازخزش فرادادهٔ پیوندهای کاتالوگ",
        "",
        f"- زمان تولید: `{utc_now()}`",
        f"- پیوندهای یکتای ورودی: **{len(items)}**",
        f"- تعداد ارجاع‌ها در کاتالوگ: **{sum(len(item.get('references', [])) for item in items)}**",
        f"- تعداد مبدأهای اولیه: **{len(initial_origins)}**؛ مبدأهای تازهٔ تغییرمسیر نیز جداگانه کنترل شدند.",
        f"- وضعیت‌ها: `{json.dumps(dict(counts), ensure_ascii=False)}`",
        "- دامنه فقط URLهای فهرست‌شده در مانیفست قبلی است؛ پیوندهای تازه از صفحه‌ها دنبال نشده‌اند.",
        "- پیش از درخواست هر مبدأ، `robots.txt` بررسی شد؛ برای `403`، `429` و robots نامشخص تلاش مجدد یا دورزدن انجام نشد.",
        "- برای PDF/رسانه/فایل‌های اداری فقط HEAD انجام شد. محتوای باینری دریافت یا ذخیره نشد.",
        "- برای صفحه‌های متنی فقط فرادادهٔ توصیفی از بخش head ثبت شد؛ HTML خام، متن صفحه، تیترهای بدنه و نمونهٔ متن ذخیره نشدند.",
        "- هر بدنهٔ متنی فقط در حافظه تا سقف محدود پردازش شد و SHA-256 بایت‌های دیده‌شده ثبت شد؛ بدنه در خروجی نگهداری نمی‌شود.",
        "- شرایط استفاده و مجوز بازنشر برای همهٔ دامنه‌ها تأیید نشده‌اند؛ `terms_status=not_verified`، `license_status=unknown` و `permission_status=needs_review` ثبت شده است.",
        "- در نتیجه، خروجی برای کاتالوگ و بررسی حقوقی است، نه محتوای آمادهٔ RAG. متن کامل/PDF فقط پس از تأیید مجوز قابل استخراج و نگهداری است.",
        "- `DERSYAR_DATA_ROOT` در محیط تنظیم نشده بود؛ این پوشه staging در workspace پروژه است و ذخیره‌سازی دائمی سرور تأیید نشده است.",
        "",
        "## شمارش بر پایهٔ دامنهٔ URL اصلی",
        "",
    ]
    text.extend(f"- `{host}`: {count}" for host, count in domains.most_common())
    text += ["", "## وضعیت robots.txt", ""]
    for origin, policy in sorted(safe_policies.items()):
        label = "مجاز به بررسی URLهای مجازشده" if policy.get("allowed") else "رد/تأییدنشده؛ URLها بررسی نشدند"
        text.append(f"- `{origin}` — HTTP {policy.get('http_status')}; {label}. {policy.get('note', '')}")
    text += [
        "",
        "## فایل‌ها",
        "",
        "- `source_metadata.jsonl`: رکورد JSON برای هر URL یکتا، شامل ارجاع کاتالوگ، وضعیت دسترسی، فرادادهٔ عمومی و هش بدنهٔ بررسی‌شده.",
        "- `source_metadata.csv`: نمای جدولی همان خروجی.",
        "- `robots_policies.json`: نتیجهٔ robots برای مبدأهای منبع و تغییرمسیر.",
        "- `extraction_errors.jsonl`: فهرست موارد ردشده یا ناموفق برای پیگیری.",
        "- `scrape_catalog_metadata.py`: اسکریپت بازتولید این مرحله با محدودیت‌های ذخیره‌سازی فوق.",
        "",
    ]
    (OUTPUT / "README.md").write_text("\n".join(text), encoding="utf-8")
    print(f"DONE: {len(items)} URLs; {dict(counts)}; output={OUTPUT}", flush=True)


if __name__ == "__main__":
    main()
