"""Official Iranian education-catalog reference authorities and validators.

Strict data-integrity rule:
- Official textbook `national_code` values and vocational program approvals are
  NEVER fabricated or guessed from memory.
- This module defines only the verified Iranian Ministry of Education portals
  (matching `docs/research/curriculum_resources/source-map.md`) plus canonical
  normalization/validation helpers shared by admin CRUD, batch import, and the
  student textbook selector.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

OFFICIAL_EDUCATION_DOMAINS: tuple[str, ...] = (
    "chap.sch.ir",
    "oerp.ir",
    "roshd.ir",
    "irtextbook.ir",
    "medu.ir",
    "tvu.ac.ir",
)

OFFICIAL_PORTAL_SOURCES: tuple[dict[str, str], ...] = (
    {
        "key": "chap_sch_ir",
        "title": "پایگاه کتاب‌های درسی (ادارهٔ کل نظارت بر نشر و توزیع مواد آموزشی)",
        "authority": "وزارت آموزش‌وپرورش — سازمان پژوهش و برنامه‌ریزی آموزشی",
        "url": "https://chap.sch.ir/",
        "scope": "کد رسمی کتاب، سال تحصیلی و فایل PDF رسمی",
    },
    {
        "key": "oerp_ir",
        "title": "سازمان پژوهش و برنامه‌ریزی آموزشی",
        "authority": "وزارت آموزش‌وپرورش",
        "url": "https://www.oerp.ir/",
        "scope": "برنامهٔ درسی ملی، مصوبات و عناوین کتاب‌ها",
    },
    {
        "key": "irtextbook_ir",
        "title": "سامانهٔ فروش و توزیع مواد آموزشی",
        "authority": "وزارت آموزش‌وپرورش",
        "url": "https://irtextbook.ir/",
        "scope": "جداول ثبت سفارش سالانه و فهرست رشته‌های فعال",
    },
    {
        "key": "roshd_ir",
        "title": "شبکهٔ ملی مدارس ایران (رشد)",
        "authority": "سازمان پژوهش و برنامه‌ریزی آموزشی",
        "url": "https://www.roshd.ir/",
        "scope": "منابع تعاملی و مستندات دوره‌های تحصیلی",
    },
    {
        "key": "medu_ir",
        "title": "وزارت آموزش‌وپرورش جمهوری اسلامی ایران",
        "authority": "وزارت آموزش‌وپرورش",
        "url": "https://medu.ir/fa/",
        "scope": "بخشنامه‌ها و مصوبات رسمی رشته‌های فنی‌وحرفه‌ای و کاردانش",
    },
)

_DIGIT_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_NATIONAL_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/_\-.]{0,63}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_MAX_URL_LENGTH = 1024


def _host_matches_official(hostname: str) -> bool:
    host = hostname.lower().rstrip(".")
    return any(host == dom or host.endswith(f".{dom}") for dom in OFFICIAL_EDUCATION_DOMAINS)


def is_official_education_url(url: str | None) -> bool:
    """Return True when `url` is a valid http(s) URL hosted on an official domain."""
    if not url or not isinstance(url, str):
        return False
    raw = url.strip()
    if not raw or _CONTROL_CHARS_RE.search(raw):
        return False
    try:
        parsed = urlparse(raw)
    except ValueError:
        return False
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return False
    if parsed.username or parsed.password:
        return False
    return _host_matches_official(parsed.hostname)


def validate_and_normalize_official_url(
    raw: str | None,
    *,
    require_official_domain: bool = False,
) -> str | None:
    """Validate and normalize an external reference URL (`source_url`/`official_url`).

    - Empty / whitespace strings normalize to ``None``.
    - Only ``http://`` and ``https://`` URLs with a valid hostname and without
      embedded credentials or control characters are permitted.
    - When ``require_official_domain=True``, the hostname must belong to
      :data:`OFFICIAL_EDUCATION_DOMAINS` (exact match or subdomain).
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("نشانی لینک رسمی باید رشتهٔ متنی معتبر باشد.")
    cleaned = _ZERO_WIDTH_RE.sub("", raw).strip()
    if not cleaned:
        return None
    if len(cleaned) > _MAX_URL_LENGTH:
        raise ValueError(f"طول لینک رسمی نمی‌تواند بیش از {_MAX_URL_LENGTH} نویسه باشد.")
    if _CONTROL_CHARS_RE.search(cleaned):
        raise ValueError("لینک رسمی شامل نویسه‌های کنترلی غیرمجاز است.")
    try:
        parsed = urlparse(cleaned)
    except ValueError as exc:
        raise ValueError("قالب لینک رسمی نامعتبر است.") from exc
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        raise ValueError("لینک رسمی باید با http:// یا https:// آغاز شود و دامنهٔ معتبر داشته باشد.")
    if parsed.username or parsed.password:
        raise ValueError("لینک رسمی نباید شامل نام کاربری یا گذرواژه باشد.")
    host = parsed.hostname.lower().rstrip(".")
    if "." not in host:
        raise ValueError("دامنهٔ لینک رسمی معتبر نیست.")
    if require_official_domain and not _host_matches_official(host):
        allowed = "، ".join(OFFICIAL_EDUCATION_DOMAINS)
        raise ValueError(
            f"دامنهٔ «{host}» جزو دامنه‌های رسمی مصوب آموزش‌وپرورش نیست ({allowed})."
        )
    return cleaned


def normalize_national_code(raw: str | None) -> str | None:
    """Normalize an official textbook `national_code` without inventing one.

    Converts Persian/Arabic-Indic numerals to ASCII digits, removes surrounding
    whitespace and zero-width markers, returns ``None`` for empty values, and
    supports Ministry codes such as ``110205``, ``211287``, or ``607/5``.
    """
    if raw is None:
        return None
    if not isinstance(raw, (str, int)):
        raise ValueError("کد رسمی کتاب باید متن یا عدد معتبر باشد.")
    cleaned = _ZERO_WIDTH_RE.sub("", str(raw)).translate(_DIGIT_TRANSLATION).strip()
    if not cleaned:
        return None
    if len(cleaned) > 64 or not _NATIONAL_CODE_RE.match(cleaned):
        raise ValueError(
            "کد رسمی کتاب نامعتبر است (فقط حروف لاتین، ارقام و نشانه‌های / - _ . مجاز است)."
        )
    return cleaned
