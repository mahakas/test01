"""Phase 8 (T8.1–T8.3): 5-Layer Multi-Stage Answer Verification Pipeline.

Layers:
  1. Printed-page citation integrity (delegates to ``grounding_guard.validate_answer_citations_strict``).
  2. Quote-in-source alignment with strict Persian normalization (ZWNJ, ی/ک, diacritics, digits).
  3. Safe symbolic math & physics verification (``math_verifier`` — SymPy / Safe AST, zero unsafe eval).
  4. Independent Verifier check: deterministic grade-appropriateness guard + optional independent
     Verifier LLM via ``ai_gateway.complete_text_via_gateway(feature_key="answer_verifier")``.
  5. Automatic repair loop (max 1 retry via ``repair_fn``) re-verified through layers 1–4,
     otherwise honest fail-closed refusal (or ``flagged`` in ``advisory`` mode).

Every run can be persisted to ``answer_verification_logs`` and linked to ``answer_feedback``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any, Awaitable, Callable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.governance import AnswerFeedback
from app.models.verification import AnswerVerificationLog, AnswerVerificationPolicy
from app.services.grounding_guard import (
    STRICT_REFUSAL_DETAIL,
    validate_answer_citations_strict,
)
from app.services.math_verifier import get_math_engine_status, verify_math_claims_in_text

logger = logging.getLogger(__name__)

VERIFIER_FEATURE_KEY = "answer_verifier"
MATH_REFUSAL_DETAIL = (
    "در بررسی خودکار محاسبات ریاضی/فیزیک این پاسخ، خطای عددی یا جبری مشاهده شد. "
    "برای جلوگیری از آموزش نادرست، پاسخ نمایش داده نشد؛ لطفاً سؤال را دوباره ارسال کن یا شماره صفحهٔ دقیق‌تر را انتخاب کن."
)
VERIFICATION_REFUSAL_DETAIL = (
    "پاسخ تولیدشده با متن منبع درسی یا سطح پایهٔ تحصیلی سازگاری کامل نداشت و توسط سامانهٔ راستی‌آزمایی رد شد."
)

# ---------------------------------------------------------------------------
# Strict Persian text normalization (ZWNJ, Arabic/Persian ی/ک, diacritics, digits)
# ---------------------------------------------------------------------------
_ARABIC_DIACRITICS_RE = re.compile(r"[\u064b-\u065f\u0670\u0640\u06d6-\u06ed]")
_ZERO_WIDTH_RE = re.compile(r"[\u200c\u200d\u200e\u200f\ufeff\u00a0]")
_CHAR_NORM_TRANS = str.maketrans(
    {
        "ي": "ی",
        "ى": "ی",
        "ئ": "ی",
        "ك": "ک",
        "ة": "ه",
        "ۀ": "ه",
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ؤ": "و",
        "۰": "0",
        "۱": "1",
        "۲": "2",
        "۳": "3",
        "۴": "4",
        "۵": "5",
        "۶": "6",
        "۷": "7",
        "۸": "8",
        "۹": "9",
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
        "٫": ".",
        "٬": "",
    }
)
_PUNCT_STRIP_RE = re.compile(r"[^\w\s\u0600-\u06FF\.]+", re.UNICODE)
_MULTI_SPACE_RE = re.compile(r"\s+")

# Explicit quoted spans inside Persian guillemets «...» or straight/curly double quotes "..."
_QUOTE_RE = re.compile(r"«([^«»]{10,400})»|\"([^\"\n]{12,400})\"|“([^“”]{12,400})”")

# Advanced high-school / university concepts inappropriate for elementary grades (1..6)
_ADVANCED_CONCEPTS_BY_MAX_GRADE: list[tuple[int, tuple[str, ...]]] = [
    (
        6,
        (
            "انتگرال",
            "مشتق",
            "دیفرانسیل",
            "ماتریس",
            "دترمینان",
            "لگاریتم",
            "حد تابع",
            "مجانب",
            "عدد مختلط",
            "مکانیک کوانتومی",
            "نسبیت خاص",
            "ترمودینامیک",
            "الکترومغناطیس ماکسول",
            "اوربیتال مولکولی",
            "هیبریداسیون",
            "integral",
            "derivative",
            "eigenvalue",
        ),
    ),
    (
        9,
        (
            "انتگرال",
            "مشتق",
            "معادله دیفرانسیل",
            "دترمینان ماتریس",
            "عدد مختلط",
            "مکانیک کوانتومی",
            "نسبیت عام",
            "لاگرانژین",
            "eigenvalue",
        ),
    ),
]


def normalize_persian_text(text: str) -> str:
    """Normalize Persian text for reliable quote-in-source and lexical matching."""
    if not text:
        return ""
    s = _ARABIC_DIACRITICS_RE.sub("", text)
    s = _ZERO_WIDTH_RE.sub(" ", s)
    s = s.translate(_CHAR_NORM_TRANS).lower()
    s = _PUNCT_STRIP_RE.sub(" ", s)
    s = _MULTI_SPACE_RE.sub(" ", s).strip()
    return s


def _normalize_compact(text: str) -> str:
    """Space-insensitive normalized form so ZWNJ differences (`می شود` vs `میشود`) match 100%."""
    return normalize_persian_text(text).replace(" ", "")


# ---------------------------------------------------------------------------
# Seeded default policies
# ---------------------------------------------------------------------------
SEED_VERIFICATION_POLICIES: list[dict[str, Any]] = [
    {
        "policy_key": "default",
        "display_name": "سیاست پایهٔ راستی‌آزمایی پاسخ (همه دروس)",
        "grade_number": None,
        "subject_key": None,
        "strictness_mode": "standard",
        "enable_citation_check": True,
        "enable_quote_check": True,
        "enable_math_check": True,
        "enable_llm_verifier": False,
        "enable_auto_repair": True,
        "min_quote_overlap": 0.72,
        "min_confidence_score": 0.65,
        "fail_closed_on_math_error": True,
        "fail_closed_on_quote_mismatch": False,
        "max_repair_attempts": 1,
        "is_active": True,
        "notes": "رد خودکار در خطای استناد صفحهٔ چاپی و خطای محاسبات ریاضی/فیزیک.",
        "updated_by": "system",
    },
    {
        "policy_key": "subject:math",
        "display_name": "ریاضی — سخت‌گیرانه (SymPy + نقل‌قول)",
        "grade_number": None,
        "subject_key": "ریاضی",
        "strictness_mode": "strict",
        "enable_citation_check": True,
        "enable_quote_check": True,
        "enable_math_check": True,
        "enable_llm_verifier": False,
        "enable_auto_repair": True,
        "min_quote_overlap": 0.75,
        "min_confidence_score": 0.72,
        "fail_closed_on_math_error": True,
        "fail_closed_on_quote_mismatch": True,
        "max_repair_attempts": 1,
        "is_active": True,
        "notes": "فعال برای کتاب‌ها و سؤالات درس ریاضی.",
        "updated_by": "system",
    },
    {
        "policy_key": "subject:physics",
        "display_name": "فیزیک — سخت‌گیرانه (فرمول‌ها و واحدها)",
        "grade_number": None,
        "subject_key": "فیزیک",
        "strictness_mode": "strict",
        "enable_citation_check": True,
        "enable_quote_check": True,
        "enable_math_check": True,
        "enable_llm_verifier": False,
        "enable_auto_repair": True,
        "min_quote_overlap": 0.75,
        "min_confidence_score": 0.72,
        "fail_closed_on_math_error": True,
        "fail_closed_on_quote_mismatch": True,
        "max_repair_attempts": 1,
        "is_active": True,
        "notes": "فعال برای کتاب‌ها و سؤالات درس فیزیک.",
        "updated_by": "system",
    },
]

_SEEDED_BINDS: set[int] = set()


async def ensure_verification_policies_seeded(session: AsyncSession) -> None:
    """Idempotently seed default verification policies (with missing-key guard)."""
    existing_keys = set(
        (await session.scalars(select(AnswerVerificationPolicy.policy_key))).all()
    )
    missing = [p for p in SEED_VERIFICATION_POLICIES if p["policy_key"] not in existing_keys]
    if not missing:
        return
    for spec in missing:
        session.add(AnswerVerificationPolicy(**spec))
    await session.flush()


@dataclass
class EffectivePolicy:
    policy_key: str = "default"
    display_name: str = "سیاست پایهٔ راستی‌آزمایی"
    strictness_mode: str = "standard"  # "off" | "advisory" | "standard" | "strict"
    enable_citation_check: bool = True
    enable_quote_check: bool = True
    enable_math_check: bool = True
    enable_llm_verifier: bool = False
    enable_auto_repair: bool = True
    min_quote_overlap: float = 0.72
    min_confidence_score: float = 0.65
    fail_closed_on_math_error: bool = True
    fail_closed_on_quote_mismatch: bool = False
    max_repair_attempts: int = 1


def _policy_from_orm(row: AnswerVerificationPolicy) -> EffectivePolicy:
    return EffectivePolicy(
        policy_key=row.policy_key,
        display_name=row.display_name,
        strictness_mode=row.strictness_mode,
        enable_citation_check=bool(row.enable_citation_check),
        enable_quote_check=bool(row.enable_quote_check),
        enable_math_check=bool(row.enable_math_check),
        enable_llm_verifier=bool(row.enable_llm_verifier),
        enable_auto_repair=bool(row.enable_auto_repair),
        min_quote_overlap=float(row.min_quote_overlap),
        min_confidence_score=float(row.min_confidence_score),
        fail_closed_on_math_error=bool(row.fail_closed_on_math_error),
        fail_closed_on_quote_mismatch=bool(row.fail_closed_on_quote_mismatch),
        max_repair_attempts=max(0, min(2, int(row.max_repair_attempts))),
    )


async def resolve_verification_policy(
    session: AsyncSession | None,
    *,
    grade_number: int | None = None,
    subject_key: str | None = None,
) -> EffectivePolicy:
    """Resolve most-specific active policy: (grade+subject) > subject > grade > default."""
    if session is None:
        return EffectivePolicy()
    try:
        rows = (
            await session.scalars(
                select(AnswerVerificationPolicy).where(
                    AnswerVerificationPolicy.is_active.is_(True)
                )
            )
        ).all()
        if not rows:
            return EffectivePolicy()
    except Exception:  # noqa: BLE001 - safe fallback on minimal fake test sessions
        return EffectivePolicy()

    norm_subj = normalize_persian_text(subject_key or "")
    best_row: AnswerVerificationPolicy | None = None
    best_score = -1

    for row in rows:
        row_subj = normalize_persian_text(row.subject_key or "")
        grade_matches = row.grade_number is not None and grade_number == row.grade_number
        subj_matches = bool(
            row_subj and norm_subj and (row_subj == norm_subj or row_subj in norm_subj)
        )

        if row.grade_number is not None and not grade_matches:
            continue
        if row_subj and not subj_matches:
            continue

        score = 0
        if grade_matches and subj_matches:
            score = 4
        elif subj_matches:
            score = 3
        elif grade_matches:
            score = 2
        elif row.policy_key == "default":
            score = 1

        if score > best_score:
            best_score = score
            best_row = row

    return _policy_from_orm(best_row) if best_row is not None else EffectivePolicy()


# ---------------------------------------------------------------------------
# Layer 1: Printed page citation check
# ---------------------------------------------------------------------------
def run_citation_layer(
    answer: str,
    citations: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    res = validate_answer_citations_strict(answer, citations)
    issues: list[dict[str, Any]] = []
    if not res["ok"]:
        issues.append(
            {
                "code": "invalid_page_citation",
                "severity": "critical",
                "invalid_page_refs": res["invalid_page_refs"],
            }
        )
    return {
        "enabled": True,
        "ok": bool(res["ok"]),
        "checked_refs": int(res.get("checked_refs", 0)),
        "invalid_page_refs": list(res.get("invalid_page_refs", [])),
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# Layer 2: Quote-in-source check (with strict Persian normalization)
# ---------------------------------------------------------------------------
def _best_quote_overlap(quote: str, source_norm: str, source_compact: str) -> float:
    q_norm = normalize_persian_text(quote)
    if not q_norm:
        return 1.0
    if q_norm in source_norm:
        return 1.0
    q_compact = q_norm.replace(" ", "")
    if q_compact and q_compact in source_compact:
        return 1.0

    q_tokens = q_norm.split()
    s_tokens = source_norm.split()
    if not q_tokens or not s_tokens:
        return 0.0

    # Sliding window token overlap + SequenceMatcher check on best window
    q_set = set(q_tokens)
    win = max(len(q_tokens), min(len(s_tokens), len(q_tokens) + 6))
    best_tok = 0.0
    best_win_text = ""
    if len(s_tokens) <= win:
        cand_tokens = s_tokens
        best_tok = len(q_set & set(cand_tokens)) / max(1, len(q_set))
        best_win_text = " ".join(cand_tokens)
    else:
        step = max(1, len(q_tokens) // 3)
        for start in range(0, len(s_tokens) - win + 1, step):
            window = s_tokens[start : start + win]
            ratio = len(q_set & set(window)) / max(1, len(q_set))
            if ratio > best_tok:
                best_tok = ratio
                best_win_text = " ".join(window)

    seq_ratio = (
        SequenceMatcher(None, q_compact, best_win_text.replace(" ", "")).ratio()
        if best_win_text
        else 0.0
    )
    # Check ordered bigrams so swapping key nouns ("جرم" <-> "نیرو") drops overlap sharply,
    # while still accepting Persian ZWNJ/diacritic variants and minor omissions.
    q_bigrams = {(q_tokens[i], q_tokens[i + 1]) for i in range(len(q_tokens) - 1)}
    w_tokens = best_win_text.split()
    w_bigrams = {(w_tokens[i], w_tokens[i + 1]) for i in range(len(w_tokens) - 1)}
    bigram_ratio = (
        len(q_bigrams & w_bigrams) / len(q_bigrams)
        if q_bigrams
        else best_tok
    )
    return round(min(1.0, 0.10 * best_tok + 0.65 * bigram_ratio + 0.25 * seq_ratio), 4)


def run_quote_in_source_layer(
    answer: str,
    source_texts: list[str] | None,
    *,
    min_overlap: float = 0.72,
    fail_closed: bool = False,
) -> dict[str, Any]:
    raw_quotes: list[str] = []
    for m in _QUOTE_RE.finditer(answer or ""):
        q = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        # Require at least 3 normalized words so short labels/terms like «قانون اول» aren't flagged.
        if len(normalize_persian_text(q).split()) >= 3:
            raw_quotes.append(q)

    if not raw_quotes:
        return {
            "enabled": True,
            "ok": True,
            "quotes_checked": 0,
            "matches": [],
            "issues": [],
        }

    joined_sources = "\n".join(t for t in (source_texts or []) if t)
    if not joined_sources.strip():
        return {
            "enabled": True,
            "ok": True,
            "quotes_checked": 0,
            "skipped_reason": "no_source_text_provided",
            "matches": [],
            "issues": [],
        }

    source_norm = normalize_persian_text(joined_sources)
    source_compact = source_norm.replace(" ", "")
    matches: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []

    for q in raw_quotes[:12]:
        overlap = _best_quote_overlap(q, source_norm, source_compact)
        passed = overlap >= min_overlap
        matches.append({"quote": q[:180], "overlap": overlap, "ok": passed})
        if not passed:
            issues.append(
                {
                    "code": "quote_not_in_source",
                    "severity": "critical" if fail_closed else "warning",
                    "quote": q[:180],
                    "overlap": overlap,
                    "min_required": min_overlap,
                }
            )

    return {
        "enabled": True,
        "ok": len(issues) == 0,
        "quotes_checked": len(matches),
        "matches": matches,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# Layer 4: Grade-appropriateness deterministic check + optional Verifier LLM
# ---------------------------------------------------------------------------
def check_grade_appropriateness_deterministic(
    answer: str,
    *,
    grade_number: int | None,
    question: str = "",
) -> list[dict[str, Any]]:
    if grade_number is None or grade_number < 1:
        return []
    ans_norm = normalize_persian_text(answer)
    q_norm = normalize_persian_text(question)
    hits: list[str] = []
    for max_grade, terms in _ADVANCED_CONCEPTS_BY_MAX_GRADE:
        if grade_number <= max_grade:
            for term in terms:
                t_norm = normalize_persian_text(term)
                if t_norm and t_norm in ans_norm and t_norm not in q_norm:
                    if term not in hits:
                        hits.append(term)
    if not hits:
        return []
    return [
        {
            "code": "above_grade_level",
            "severity": "critical" if grade_number <= 6 else "warning",
            "grade_number": grade_number,
            "advanced_terms": hits[:8],
        }
    ]


async def run_llm_verifier_layer(
    *,
    question: str,
    answer: str,
    source_texts: list[str] | None,
    grade_number: int | None,
    subject_key: str | None,
    session: AsyncSession | None,
    user_id: str | None,
    session_id: str | None,
    enabled: bool,
    strict_mode: bool,
) -> dict[str, Any]:
    grade_issues = check_grade_appropriateness_deterministic(
        answer, grade_number=grade_number, question=question
    )
    if not enabled:
        return {
            "enabled": False,
            "llm_called": False,
            "ok": len([i for i in grade_issues if i["severity"] == "critical"]) == 0,
            "grade_appropriate": len(grade_issues) == 0,
            "contradicts_source": None,
            "issues": grade_issues,
        }

    from app.core.config import get_settings
    from app.services.ai_gateway import CallContext, complete_text_via_gateway

    settings = get_settings()
    excerpt = "\n---\n".join((t or "")[:1200] for t in (source_texts or [])[:4])
    system_prompt = (
        "تو یک راستی‌آزمای مستقل و سخت‌گیر کتاب‌های درسی ایران هستی. "
        "پاسخ معلم را نسبت به متن منبع درسی و پایهٔ تحصیلی بررسی کن و فقط JSON معتبر برگردان:\n"
        '{"ok": true|false, "contradicts_source": true|false, "grade_appropriate": true|false, '
        '"confidence": 0.0..1.0, "issues": ["..."], "reasoning": "..."}'
    )
    user_prompt = (
        f"پایه تحصیلی: {grade_number or 'نامشخص'} | درس: {subject_key or 'نامشخص'}\n"
        f"سؤال دانش‌آموز: {question[:600]}\n"
        f"متن منابع درسی:\n{excerpt or '(متن منبعی ارائه نشده)'}\n\n"
        f"پاسخ پیشنهادی معلم:\n{answer[:2000]}"
    )

    try:
        gw_res = await complete_text_via_gateway(
            ctx=CallContext(
                feature_key=VERIFIER_FEATURE_KEY,
                user_id=user_id,
                session_id=session_id,
            ),
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model=settings.tutor_model,
            session=session,
        )
        raw = (gw_res.content or "").strip()
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        parsed = json.loads(match.group(0) if match else raw)
        contradicts = bool(parsed.get("contradicts_source", False))
        grade_ok = bool(parsed.get("grade_appropriate", True)) and not any(
            i["severity"] == "critical" for i in grade_issues
        )
        llm_ok = bool(parsed.get("ok", True)) and not contradicts and grade_ok
        issues = list(grade_issues)
        if contradicts:
            issues.append(
                {
                    "code": "llm_source_contradiction",
                    "severity": "critical",
                    "reasoning": str(parsed.get("reasoning") or "")[:300],
                }
            )
        if not bool(parsed.get("grade_appropriate", True)):
            issues.append(
                {
                    "code": "llm_above_grade_level",
                    "severity": "critical" if strict_mode else "warning",
                    "reasoning": str(parsed.get("reasoning") or "")[:300],
                }
            )
        for text_issue in parsed.get("issues") or []:
            if isinstance(text_issue, str) and text_issue.strip():
                issues.append(
                    {
                        "code": "llm_verifier_issue",
                        "severity": "critical" if not llm_ok else "warning",
                        "detail": text_issue.strip()[:240],
                    }
                )
        return {
            "enabled": True,
            "llm_called": True,
            "ok": llm_ok,
            "contradicts_source": contradicts,
            "grade_appropriate": grade_ok,
            "llm_confidence": float(parsed.get("confidence", 0.9 if llm_ok else 0.2)),
            "reasoning": str(parsed.get("reasoning") or "")[:300],
            "audit_id": gw_res.audit_id,
            "issues": issues,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("answer_verifier.llm_failed err=%s", type(exc).__name__)
        issues = list(grade_issues)
        issues.append(
            {
                "code": "llm_verifier_unavailable",
                "severity": "critical" if strict_mode else "warning",
                "detail": type(exc).__name__,
            }
        )
        # Fail-closed in strict mode when LLM verifier was explicitly required.
        return {
            "enabled": True,
            "llm_called": True,
            "ok": not strict_mode and len(grade_issues) == 0,
            "contradicts_source": None,
            "grade_appropriate": len(grade_issues) == 0,
            "issues": issues,
        }


# ---------------------------------------------------------------------------
# Full 5-layer pipeline + repair loop
# ---------------------------------------------------------------------------
RepairFn = Callable[[str, list[dict[str, Any]]], Awaitable[str]]


@dataclass
class VerificationOutcome:
    verdict: str  # "pass" | "repaired" | "refused" | "flagged"
    final_answer: str
    original_answer: str
    confidence_score: float
    confidence_label: str  # "high" | "medium" | "low" | "refused"
    refusal_reason: str | None  # "invalid_citation" | "math_error" | "verification_failed" | None
    policy_key: str
    strictness_mode: str
    citation_ok: bool
    quote_ok: bool
    math_ok: bool
    llm_ok: bool | None
    repair_attempted: bool
    repair_succeeded: bool
    math_engine: str
    math_claims_checked: int
    quote_claims_checked: int
    issues: list[dict[str, Any]] = field(default_factory=list)
    layer_results: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0
    log_id: str | None = None

    def to_student_summary(self) -> dict[str, Any]:
        if self.verdict == "refused":
            badge_fa = "رد شده توسط سامانهٔ راستی‌آزمایی"
        elif self.verdict == "repaired":
            badge_fa = "اصلاح و تأیید خودکار"
        elif self.verdict == "flagged" or self.confidence_label == "low":
            badge_fa = "نیازمند احتیاط / بررسی"
        elif self.math_claims_checked > 0 and self.math_ok:
            badge_fa = "تأیید استناد و محاسبات"
        else:
            badge_fa = "تأییدشده با منبع درسی"
        return {
            "log_id": self.log_id,
            "verdict": self.verdict,
            "confidence_score": round(self.confidence_score, 3),
            "confidence_label": self.confidence_label,
            "citation_ok": self.citation_ok,
            "quote_ok": self.quote_ok,
            "math_ok": self.math_ok,
            "llm_ok": self.llm_ok,
            "math_claims_checked": self.math_claims_checked,
            "quote_claims_checked": self.quote_claims_checked,
            "repaired": self.repair_succeeded,
            "issues_count": len(self.issues),
            "badge_fa": badge_fa,
        }


def _compute_confidence(
    *,
    citation_ok: bool,
    quote_layer: dict[str, Any],
    math_layer: dict[str, Any],
    llm_layer: dict[str, Any],
    repaired: bool,
    refused: bool,
) -> tuple[float, str]:
    if refused:
        return 0.0, "refused"
    score = 1.0
    if not citation_ok:
        score -= 0.55
    if not quote_layer.get("ok", True):
        score -= 0.25 * min(2, len(quote_layer.get("issues") or []))
    if not math_layer.get("ok", True):
        score -= 0.50
    if llm_layer.get("llm_called") and llm_layer.get("ok") is False:
        score -= 0.45
    elif llm_layer.get("grade_appropriate") is False:
        score -= 0.30
    if llm_layer.get("llm_confidence") is not None:
        score = min(score, float(llm_layer["llm_confidence"]))
    if repaired:
        score = max(0.70, score - 0.05)
    score = round(max(0.0, min(1.0, score)), 3)
    if score >= 0.8:
        return score, "high"
    if score >= 0.55:
        return score, "medium"
    return score, "low"


async def _evaluate_four_layers(
    *,
    question: str,
    answer: str,
    citations: list[dict[str, Any]] | None,
    source_texts: list[str] | None,
    grade_number: int | None,
    subject_key: str | None,
    policy: EffectivePolicy,
    session: AsyncSession | None,
    user_id: str | None,
    session_id: str | None,
    force_math_engine: str | None,
    math_timeout_sec: float,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    strict_mode = policy.strictness_mode == "strict"

    # Run CPU-bound lightweight checks concurrently with optional LLM verifier.
    async def _do_citation() -> dict[str, Any]:
        if not policy.enable_citation_check:
            return {"enabled": False, "ok": True, "checked_refs": 0, "invalid_page_refs": [], "issues": []}
        return run_citation_layer(answer, citations)

    async def _do_quote() -> dict[str, Any]:
        if not policy.enable_quote_check:
            return {"enabled": False, "ok": True, "quotes_checked": 0, "matches": [], "issues": []}
        return await asyncio.to_thread(
            run_quote_in_source_layer,
            answer,
            source_texts,
            min_overlap=policy.min_quote_overlap,
            fail_closed=bool(policy.fail_closed_on_quote_mismatch or strict_mode),
        )

    async def _do_math() -> dict[str, Any]:
        if not policy.enable_math_check:
            return {
                "enabled": False,
                "ok": True,
                "engine": "none",
                "sympy_available": get_math_engine_status()["sympy_available"],
                "claims_checked": 0,
                "claims_passed": 0,
                "claims_failed": 0,
                "claims_skipped": 0,
                "timed_out": False,
                "claims": [],
                "issues": [],
            }
        rep = await asyncio.to_thread(
            verify_math_claims_in_text,
            answer,
            timeout_sec=math_timeout_sec,
            force_engine=force_math_engine,
        )
        issues = list(rep.issues)
        if not (policy.fail_closed_on_math_error or strict_mode):
            issues = [{**i, "severity": "warning"} for i in issues]
        return {
            "enabled": True,
            "ok": rep.ok,
            "engine": rep.engine,
            "sympy_available": rep.sympy_available,
            "claims_checked": rep.claims_checked,
            "claims_passed": rep.claims_passed,
            "claims_failed": rep.claims_failed,
            "claims_skipped": rep.claims_skipped,
            "timed_out": rep.timed_out,
            "claims": rep.claims[:20],
            "issues": issues,
        }

    async def _do_llm() -> dict[str, Any]:
        return await run_llm_verifier_layer(
            question=question,
            answer=answer,
            source_texts=source_texts,
            grade_number=grade_number,
            subject_key=subject_key,
            session=session,
            user_id=user_id,
            session_id=session_id,
            enabled=policy.enable_llm_verifier,
            strict_mode=strict_mode,
        )

    cit, quo, mth, llm = await asyncio.gather(_do_citation(), _do_quote(), _do_math(), _do_llm())
    all_issues = [
        *(cit.get("issues") or []),
        *(quo.get("issues") or []),
        *(mth.get("issues") or []),
        *(llm.get("issues") or []),
    ]
    return {"citation": cit, "quote": quo, "math": mth, "llm": llm}, all_issues


def _pick_refusal(issues: list[dict[str, Any]]) -> tuple[str, str]:
    codes = {i.get("code") for i in issues if i.get("severity") == "critical"}
    if "invalid_page_citation" in codes:
        return STRICT_REFUSAL_DETAIL, "invalid_citation"
    if "math_error" in codes:
        return MATH_REFUSAL_DETAIL, "math_error"
    return VERIFICATION_REFUSAL_DETAIL, "verification_failed"


async def verify_answer_pipeline(
    *,
    question: str,
    answer: str,
    citations: list[dict[str, Any]] | None = None,
    source_texts: list[str] | None = None,
    grade_number: int | None = None,
    subject_key: str | None = None,
    policy: EffectivePolicy | None = None,
    session: AsyncSession | None = None,
    audit_id: str | None = None,
    user_id: str | None = None,
    book_id: int | None = None,
    session_id: str | None = None,
    feature_key: str = "chat",
    repair_fn: RepairFn | None = None,
    persist: bool = True,
    force_math_engine: str | None = None,
    math_timeout_sec: float = 1.5,
) -> VerificationOutcome:
    """Execute the full 5-layer answer verification pipeline and optionally persist the log."""
    t0 = time.perf_counter()
    eff_policy = policy or await resolve_verification_policy(
        session, grade_number=grade_number, subject_key=subject_key
    )

    if eff_policy.strictness_mode == "off":
        # Even in "off" mode, preserve Phase 09 strict citation integrity as baseline safety.
        cit = run_citation_layer(answer, citations)
        refused = not cit["ok"]
        elapsed = int((time.perf_counter() - t0) * 1000)
        return VerificationOutcome(
            verdict="refused" if refused else "pass",
            final_answer=STRICT_REFUSAL_DETAIL if refused else answer,
            original_answer=answer,
            confidence_score=0.0 if refused else 1.0,
            confidence_label="refused" if refused else "high",
            refusal_reason="invalid_citation" if refused else None,
            policy_key=eff_policy.policy_key,
            strictness_mode="off",
            citation_ok=cit["ok"],
            quote_ok=True,
            math_ok=True,
            llm_ok=None,
            repair_attempted=False,
            repair_succeeded=False,
            math_engine="none",
            math_claims_checked=0,
            quote_claims_checked=0,
            issues=cit["issues"],
            layer_results={"citation": cit, "repair": {"attempted": False, "succeeded": False}},
            latency_ms=elapsed,
        )

    layers, issues = await _evaluate_four_layers(
        question=question,
        answer=answer,
        citations=citations,
        source_texts=source_texts,
        grade_number=grade_number,
        subject_key=subject_key,
        policy=eff_policy,
        session=session,
        user_id=user_id,
        session_id=session_id,
        force_math_engine=force_math_engine,
        math_timeout_sec=math_timeout_sec,
    )
    critical = [i for i in issues if i.get("severity") == "critical"]

    repair_attempted = False
    repair_succeeded = False
    final_answer = answer
    initial_issues = list(issues)

    # Layer 5: 1 retry auto-repair loop if critical issues found and repair_fn is provided.
    if (
        critical
        and repair_fn is not None
        and eff_policy.enable_auto_repair
        and eff_policy.max_repair_attempts >= 1
    ):
        for _attempt in range(eff_policy.max_repair_attempts):
            repair_attempted = True
            try:
                candidate = await repair_fn(final_answer, critical)
            except Exception as exc:  # noqa: BLE001
                logger.warning("answer_verifier.repair_failed err=%s", type(exc).__name__)
                break
            if not candidate or not candidate.strip():
                break
            r_layers, r_issues = await _evaluate_four_layers(
                question=question,
                answer=candidate,
                citations=citations,
                source_texts=source_texts,
                grade_number=grade_number,
                subject_key=subject_key,
                policy=eff_policy,
                session=session,
                user_id=user_id,
                session_id=session_id,
                force_math_engine=force_math_engine,
                math_timeout_sec=math_timeout_sec,
            )
            r_critical = [i for i in r_issues if i.get("severity") == "critical"]
            if not r_critical:
                final_answer = candidate
                layers = r_layers
                issues = r_issues
                critical = []
                repair_succeeded = True
                break
            # Keep the latest critical issues for diagnostics
            layers = r_layers
            issues = r_issues
            critical = r_critical

    refusal_reason: str | None = None
    if critical:
        # In advisory mode only fabricated citations fail-closed; others are flagged for review.
        has_bad_citation = any(i.get("code") == "invalid_page_citation" for i in critical)
        if eff_policy.strictness_mode == "advisory" and not has_bad_citation:
            verdict = "flagged"
        else:
            verdict = "refused"
            final_answer, refusal_reason = _pick_refusal(critical)
    elif repair_succeeded:
        verdict = "repaired"
    elif issues:
        verdict = "flagged"
    else:
        verdict = "pass"

    citation_ok = bool(layers["citation"]["ok"])
    quote_ok = bool(layers["quote"]["ok"])
    math_ok = bool(layers["math"]["ok"])
    llm_ok: bool | None = (
        bool(layers["llm"]["ok"])
        if layers["llm"].get("llm_called") or layers["llm"].get("grade_appropriate") is False
        else None
    )

    conf_score, conf_label = _compute_confidence(
        citation_ok=citation_ok,
        quote_layer=layers["quote"],
        math_layer=layers["math"],
        llm_layer=layers["llm"],
        repaired=repair_succeeded,
        refused=(verdict == "refused"),
    )

    layers["repair"] = {
        "attempted": repair_attempted,
        "succeeded": repair_succeeded,
        "initial_issues_count": len(initial_issues),
    }
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    outcome = VerificationOutcome(
        verdict=verdict,
        final_answer=final_answer,
        original_answer=answer,
        confidence_score=conf_score,
        confidence_label=conf_label,
        refusal_reason=refusal_reason,
        policy_key=eff_policy.policy_key,
        strictness_mode=eff_policy.strictness_mode,
        citation_ok=citation_ok,
        quote_ok=quote_ok,
        math_ok=math_ok,
        llm_ok=llm_ok,
        repair_attempted=repair_attempted,
        repair_succeeded=repair_succeeded,
        math_engine=str(layers["math"].get("engine") or "none"),
        math_claims_checked=int(layers["math"].get("claims_checked") or 0),
        quote_claims_checked=int(layers["quote"].get("quotes_checked") or 0),
        issues=issues,
        layer_results=layers,
        latency_ms=elapsed_ms,
    )

    if persist and session is not None:
        outcome.log_id = await persist_verification_log(
            session,
            outcome=outcome,
            question=question,
            audit_id=audit_id,
            user_id=user_id,
            book_id=book_id,
            session_id=session_id,
            feature_key=feature_key,
            grade_number=grade_number,
            subject_key=subject_key,
        )

    return outcome


async def persist_verification_log(
    session: AsyncSession,
    *,
    outcome: VerificationOutcome,
    question: str,
    audit_id: str | None = None,
    user_id: str | None = None,
    book_id: int | None = None,
    session_id: str | None = None,
    feature_key: str = "chat",
    grade_number: int | None = None,
    subject_key: str | None = None,
    feedback_id: str | None = None,
) -> str | None:
    try:
        needs_human_review = outcome.verdict in {"refused", "flagged"} or (
            outcome.verdict == "repaired" and outcome.confidence_score < 0.75
        )
        row = AnswerVerificationLog(
            audit_id=audit_id,
            feedback_id=feedback_id,
            user_id=user_id,
            book_id=book_id,
            session_id=session_id,
            feature_key=feature_key,
            grade_number=grade_number,
            subject_key=(subject_key or None),
            policy_key=outcome.policy_key,
            strictness_mode=outcome.strictness_mode,
            verdict=outcome.verdict,
            confidence_score=outcome.confidence_score,
            confidence_label=outcome.confidence_label,
            citation_ok=outcome.citation_ok,
            quote_ok=outcome.quote_ok,
            math_ok=outcome.math_ok,
            llm_ok=outcome.llm_ok,
            repair_attempted=outcome.repair_attempted,
            repair_succeeded=outcome.repair_succeeded,
            math_engine=outcome.math_engine,
            math_claims_checked=outcome.math_claims_checked,
            quote_claims_checked=outcome.quote_claims_checked,
            issues_count=len(outcome.issues),
            latency_ms=outcome.latency_ms,
            question_preview=(question or "")[:400],
            original_answer_preview=(outcome.original_answer or "")[:600],
            final_answer_preview=(outcome.final_answer or "")[:600],
            layer_results_json=outcome.layer_results,
            review_status="pending" if needs_human_review else "none",
        )
        session.add(row)
        await session.flush()
        return row.id
    except Exception:  # noqa: BLE001 - never break student chat on log write failure
        logger.exception("answer_verifier.persist_failed")
        return None


async def link_feedback_to_verification(
    session: AsyncSession,
    *,
    feedback_id: str,
    audit_id: str | None,
    verdict: str,
) -> int:
    """Attach a student's ``answer_feedback`` row to matching ``answer_verification_logs``."""
    if not audit_id:
        return 0
    rows = (
        await session.scalars(
            select(AnswerVerificationLog).where(AnswerVerificationLog.audit_id == audit_id)
        )
    ).all()
    linked = 0
    for row in rows:
        row.feedback_id = feedback_id
        if verdict == "down" and row.review_status == "none":
            row.review_status = "pending"
        linked += 1
    if linked:
        await session.flush()
    return linked


# ---------------------------------------------------------------------------
# Serializers & Admin Analytics Overview
# ---------------------------------------------------------------------------
def serialize_policy(row: AnswerVerificationPolicy) -> dict[str, Any]:
    return {
        "id": row.id,
        "policy_key": row.policy_key,
        "display_name": row.display_name,
        "grade_number": row.grade_number,
        "subject_key": row.subject_key,
        "strictness_mode": row.strictness_mode,
        "enable_citation_check": bool(row.enable_citation_check),
        "enable_quote_check": bool(row.enable_quote_check),
        "enable_math_check": bool(row.enable_math_check),
        "enable_llm_verifier": bool(row.enable_llm_verifier),
        "enable_auto_repair": bool(row.enable_auto_repair),
        "min_quote_overlap": float(row.min_quote_overlap),
        "min_confidence_score": float(row.min_confidence_score),
        "fail_closed_on_math_error": bool(row.fail_closed_on_math_error),
        "fail_closed_on_quote_mismatch": bool(row.fail_closed_on_quote_mismatch),
        "max_repair_attempts": int(row.max_repair_attempts),
        "is_active": bool(row.is_active),
        "notes": row.notes,
        "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def serialize_verification_log(
    row: AnswerVerificationLog,
    *,
    feedback: AnswerFeedback | None = None,
) -> dict[str, Any]:
    return {
        "id": row.id,
        "audit_id": row.audit_id,
        "feedback_id": row.feedback_id,
        "feedback": (
            {
                "id": feedback.id,
                "verdict": feedback.verdict,
                "reason": feedback.reason,
                "note": feedback.note,
            }
            if feedback is not None
            else None
        ),
        "user_id": row.user_id,
        "book_id": row.book_id,
        "session_id": row.session_id,
        "feature_key": row.feature_key,
        "grade_number": row.grade_number,
        "subject_key": row.subject_key,
        "policy_key": row.policy_key,
        "strictness_mode": row.strictness_mode,
        "verdict": row.verdict,
        "confidence_score": round(float(row.confidence_score), 3),
        "confidence_label": row.confidence_label,
        "citation_ok": bool(row.citation_ok),
        "quote_ok": bool(row.quote_ok),
        "math_ok": bool(row.math_ok),
        "llm_ok": row.llm_ok,
        "repair_attempted": bool(row.repair_attempted),
        "repair_succeeded": bool(row.repair_succeeded),
        "math_engine": row.math_engine,
        "math_claims_checked": int(row.math_claims_checked),
        "quote_claims_checked": int(row.quote_claims_checked),
        "issues_count": int(row.issues_count),
        "latency_ms": int(row.latency_ms),
        "question_preview": row.question_preview,
        "original_answer_preview": row.original_answer_preview,
        "final_answer_preview": row.final_answer_preview,
        "layer_results": row.layer_results_json or {},
        "review_status": row.review_status,
        "reviewed_by": row.reviewed_by,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "reviewer_note": row.reviewer_note,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def get_verification_overview(
    session: AsyncSession,
    *,
    days: int = 30,
) -> dict[str, Any]:
    await ensure_verification_policies_seeded(session)
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, min(365, days)))
    rows = (
        await session.scalars(
            select(AnswerVerificationLog).where(AnswerVerificationLog.created_at >= cutoff)
        )
    ).all()

    total = len(rows)
    counts = {"pass": 0, "repaired": 0, "refused": 0, "flagged": 0}
    layer_failures = {"citation": 0, "quote": 0, "math": 0, "llm_or_grade": 0}
    daily: dict[str, dict[str, int]] = defaultdict(
        lambda: {"pass": 0, "repaired": 0, "refused": 0, "flagged": 0, "total": 0}
    )
    by_subject: dict[str, dict[str, int]] = defaultdict(
        lambda: {"pass": 0, "repaired": 0, "refused": 0, "flagged": 0, "total": 0}
    )
    latency_sum = 0
    conf_sum = 0.0
    with_feedback = 0

    for r in rows:
        v = r.verdict if r.verdict in counts else "flagged"
        counts[v] += 1
        if not r.citation_ok:
            layer_failures["citation"] += 1
        if not r.quote_ok:
            layer_failures["quote"] += 1
        if not r.math_ok:
            layer_failures["math"] += 1
        if r.llm_ok is False:
            layer_failures["llm_or_grade"] += 1
        latency_sum += int(r.latency_ms or 0)
        conf_sum += float(r.confidence_score or 0.0)
        if r.feedback_id:
            with_feedback += 1

        day_key = r.created_at.strftime("%Y-%m-%d") if r.created_at else "unknown"
        daily[day_key][v] += 1
        daily[day_key]["total"] += 1

        subj = r.subject_key or "عمومی"
        by_subject[subj][v] += 1
        by_subject[subj]["total"] += 1

    pending_review_count = int(
        await session.scalar(
            select(func.count(AnswerVerificationLog.id)).where(
                AnswerVerificationLog.review_status == "pending"
            )
        )
        or 0
    )
    policy_count = int(
        await session.scalar(select(func.count(AnswerVerificationPolicy.id))) or 0
    )

    def _pct(part: int) -> float:
        return round((part / total) * 100.0, 2) if total > 0 else 0.0

    return {
        "window_days": days,
        "engine_status": get_math_engine_status(),
        "policy_count": policy_count,
        "totals": {
            "total": total,
            "pass": counts["pass"],
            "repaired": counts["repaired"],
            "refused": counts["refused"],
            "flagged": counts["flagged"],
            "pass_rate_pct": _pct(counts["pass"]),
            "repair_rate_pct": _pct(counts["repaired"]),
            "refuse_rate_pct": _pct(counts["refused"]),
            "flagged_rate_pct": _pct(counts["flagged"]),
            "avg_latency_ms": round(latency_sum / total, 1) if total > 0 else 0.0,
            "avg_confidence": round(conf_sum / total, 3) if total > 0 else 1.0,
            "pending_review_count": pending_review_count,
            "linked_feedback_count": with_feedback,
        },
        "layer_failures": layer_failures,
        "daily_series": [
            {"date": day, **vals} for day, vals in sorted(daily.items())
        ],
        "by_subject": [
            {"subject_key": s, **vals}
            for s, vals in sorted(by_subject.items(), key=lambda kv: -kv[1]["total"])[:12]
        ],
    }
