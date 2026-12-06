"""Optional Reranker & Official-vs-Supplement Source Weighting (Phase 6 — T6.2 & T6.3).

Supports four explicit modes:
- ``off``: preserves incoming RRF/baseline rank with transparent rank telemetry.
- ``lexical_cross`` (default, zero-dependency): deterministic Persian/LaTeX-aware
  cross-scoring combining saturated term overlap, exact phrase matches, token
  proximity, heading overlap, query-intent chunk-type affinity, and source weight.
- ``http``: calls an external Cross-Encoder endpoint (e.g. TEI / ``bge-reranker-v2-m3``
  / Cohere-compatible ``/rerank``), safely falling back to ``lexical_cross`` on error.
- ``llm``: routes through ``ai_gateway`` using feature key ``rag_reranker``, safely
  falling back to ``lexical_cross`` if unconfigured or unreachable.
"""

from __future__ import annotations

from collections.abc import Sequence
import json
import logging
import math
import re
import time
from typing import Any, Literal

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.services.rag_chunking_service import normalize_for_rag

logger = logging.getLogger(__name__)

RerankerMode = Literal["off", "lexical_cross", "llm", "http"]
VALID_SOURCE_TYPES: tuple[str, ...] = ("official", "supplement")

_PERSIAN_STOP = frozenset(
    {
        "از", "است", "این", "آن", "با", "بر", "برای", "به", "تا", "چه", "چرا",
        "چطور", "چگونه", "چیست", "دارد", "دارند", "در", "دهد", "را", "شود",
        "شد", "می", "که", "کدام", "کند", "کنید", "لطفا", "نیست", "ها", "های",
        "هست", "و", "یا", "یعنی", "یک", "هم", "اگر", "اما", "چند",
    }
)

_MATH_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+|\\[a-zA-Z]+")
_INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "formula": ("فرمول", "رابطه", "معادله", "قانون", "محاسبه", "latex", "تساوی", "شتاب", "سرعت"),
    "table": ("جدول", "مقایسه", "داده", "آمار", "مقادیر", "یکا", "ستون", "ردیف"),
    "exercise": ("تمرین", "مثال", "مسئله", "فعالیت", "پرسش", "خودآزمایی", "آزمایش", "حل"),
    "figure": ("شکل", "نمودار", "تصویر", "منحنی", "دیاگرام", "مدار", "محور"),
}


def normalize_source_type(value: str | None) -> str:
    cleaned = (value or "official").strip().lower()
    if cleaned in {"supplement", "supplementary", "auxiliary", "کمک‌درسی"}:
        return "supplement"
    return "official"


def source_type_label_fa(source_type: str | None) -> str:
    return "منبع کمک‌درسی" if normalize_source_type(source_type) == "supplement" else "منبع رسمی درسی"


def source_type_weight(
    source_type: str | None,
    *,
    official_weight: float | None = None,
    supplement_weight: float | None = None,
) -> float:
    settings = get_settings()
    w_off = float(
        official_weight
        if official_weight is not None
        else getattr(settings, "rag_official_weight", 1.0)
    )
    w_sup = float(
        supplement_weight
        if supplement_weight is not None
        else getattr(settings, "rag_supplement_weight", 0.72)
    )
    return w_sup if normalize_source_type(source_type) == "supplement" else w_off


def apply_source_type_weights(
    candidates: Sequence[dict[str, Any]],
    *,
    official_weight: float | None = None,
    supplement_weight: float | None = None,
) -> list[dict[str, Any]]:
    """Annotate candidates with Persian source labels and apply official vs supplement weights."""
    out: list[dict[str, Any]] = []
    for item in candidates:
        row = dict(item)
        st = normalize_source_type(row.get("source_type"))
        weight = source_type_weight(
            st, official_weight=official_weight, supplement_weight=supplement_weight
        )
        base_score = float(row.get("score") or 0.0)
        row["source_type"] = st
        row["source_label_fa"] = source_type_label_fa(st)
        row["source_weight"] = round(weight, 4)
        row["pre_weight_score"] = round(base_score, 6)
        row["score"] = round(base_score * weight, 6)
        out.append(row)
    out.sort(key=lambda r: (float(r.get("score") or 0.0), 1 if r.get("source_type") == "official" else 0), reverse=True)
    return out


def _query_terms(query: str) -> list[str]:
    norm = normalize_for_rag(query)
    raw = re.findall(r"[\w]+", norm)
    terms = [t for t in raw if len(t) > 1 and t not in _PERSIAN_STOP]
    return list(dict.fromkeys(terms or raw))


def _proximity_bonus(terms: list[str], doc_tokens: list[str]) -> float:
    """Reward passages where distinct query terms appear close together (min span)."""
    if len(terms) < 2 or not doc_tokens:
        return 0.0
    positions: dict[str, list[int]] = {}
    term_set = set(terms)
    for idx, tok in enumerate(doc_tokens):
        if tok in term_set and len(positions.setdefault(tok, [])) < 8:
            positions[tok].append(idx)
    if len(positions) < 2:
        return 0.0
    found_keys = list(positions.keys())[:6]
    # Compute minimum pairwise distance across distinct matched query terms
    min_pair_dists: list[int] = []
    for i in range(len(found_keys)):
        for j in range(i + 1, len(found_keys)):
            best = min(
                abs(a - b)
                for a in positions[found_keys[i]]
                for b in positions[found_keys[j]]
            )
            min_pair_dists.append(best)
    if not min_pair_dists:
        return 0.0
    avg_dist = sum(min_pair_dists) / len(min_pair_dists)
    return 1.0 / (1.0 + math.log1p(max(0.0, avg_dist - 1.0)))


def _score_lexical_cross(
    query: str,
    terms: list[str],
    math_tokens: set[str],
    intent_types: set[str],
    doc: dict[str, Any],
    *,
    idf: dict[str, float],
    avg_doc_len: float,
) -> float:
    text = str(doc.get("content_markdown") or doc.get("markdown_content") or "")
    heading = str(doc.get("heading_path") or doc.get("chapter_title") or "")
    norm_text = str(doc.get("normalized_text") or normalize_for_rag(text))
    norm_heading = normalize_for_rag(heading)
    norm_query = normalize_for_rag(query)

    doc_tokens = re.findall(r"[\w]+", norm_text)
    doc_len = max(1, len(doc_tokens))
    tf_counts: dict[str, int] = {}
    for tok in doc_tokens:
        tf_counts[tok] = tf_counts.get(tok, 0) + 1

    # BM25-like saturated relevance
    k1 = 1.4
    b = 0.65
    bm25 = 0.0
    matched = 0
    for term in terms:
        tf = tf_counts.get(term, 0)
        if tf == 0 and len(term) >= 4:
            # Handle common Persian morphological prefixes/suffixes safely
            tf = sum(1 for tok in doc_tokens if term in tok)
        if tf > 0:
            matched += 1
            denom = tf + k1 * (1.0 - b + b * (doc_len / max(1.0, avg_doc_len)))
            bm25 += idf.get(term, 1.0) * ((tf * (k1 + 1.0)) / denom)

    coverage = matched / max(1, len(terms))
    phrase_bonus = 0.45 if (len(norm_query) >= 4 and norm_query in norm_text) else 0.0
    # Bigram exact matches
    bigram_bonus = 0.0
    if len(terms) >= 2:
        bigrams = [f"{terms[i]} {terms[i + 1]}" for i in range(len(terms) - 1)]
        hits = sum(1 for bg in bigrams if bg in norm_text)
        bigram_bonus = 0.35 * (hits / len(bigrams))

    prox = 0.30 * _proximity_bonus(terms, doc_tokens)

    # Heading relevance boost
    heading_bonus = 0.0
    if norm_heading and terms:
        h_hits = sum(1 for t in terms if t in norm_heading)
        heading_bonus = 0.25 * (h_hits / len(terms))

    # Math/symbol exact boost
    math_bonus = 0.0
    if math_tokens:
        doc_math = {m.casefold() for m in _MATH_TOKEN_RE.findall(text)}
        m_hits = len(math_tokens & doc_math)
        math_bonus = 0.25 * (m_hits / len(math_tokens))

    # Chunk-type affinity boost (formula/table/exercise/figure)
    ctype = str(doc.get("chunk_type") or "text")
    type_bonus = 0.14 if ctype in intent_types else 0.0

    # Mild blend with baseline RRF score so dense signals stay preserved
    base_prior = 0.15 * float(doc.get("pre_weight_score", doc.get("score") or 0.0))

    raw_score = (0.35 * bm25) + (0.40 * coverage) + phrase_bonus + bigram_bonus + prox + heading_bonus + math_bonus + type_bonus + base_prior
    weight = float(doc.get("source_weight") or 1.0)
    return round(raw_score * weight, 6)


async def _call_http_reranker(
    query: str,
    docs: Sequence[str],
    *,
    url: str,
    model: str,
    api_key: str | None,
    timeout_s: float,
) -> list[float]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {"model": model, "query": query, "documents": list(docs), "texts": list(docs)}
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    scores = [0.0] * len(docs)
    # TEI format: [{"index": 0, "score": 0.9}, ...]
    if isinstance(data, list):
        for entry in data:
            idx = int(entry["index"])
            if 0 <= idx < len(scores):
                scores[idx] = float(entry["score"])
        return scores
    # Cohere / Jina format: {"results": [{"index": 0, "relevance_score": 0.9}, ...]}
    if isinstance(data, dict) and isinstance(data.get("results"), list):
        for entry in data["results"]:
            idx = int(entry["index"])
            if 0 <= idx < len(scores):
                scores[idx] = float(entry.get("relevance_score", entry.get("score", 0.0)))
        return scores
    raise ValueError("unexpected HTTP reranker response shape")


async def _call_llm_reranker(
    query: str,
    docs: Sequence[str],
    *,
    session: AsyncSession | None,
) -> list[float]:
    from app.services.ai_gateway import CallContext, complete_via_gateway

    snippets = "\n".join(
        f"[{i}] {d[:360].replace(chr(10), ' ')}" for i, d in enumerate(docs)
    )
    prompt = (
        "به هر قطعه از کتاب درسی بر اساس میزان پاسخگویی مستقیم به پرسش، امتیاز بین 0 تا 1 بده. "
        "فقط JSON معتبر به شکل {\"scores\": [{\"index\": 0, \"score\": 0.9}]} برگردان.\n"
        f"پرسش: {query}\nقطعات:\n{snippets}"
    )
    result = await complete_via_gateway(
        ctx=CallContext(feature_key="rag_reranker"),
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
        max_tokens=400,
        session=session,
    )
    raw = str(result.content or "").strip()
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise ValueError("LLM reranker did not return JSON")
    parsed = json.loads(match.group(0))
    scores = [0.0] * len(docs)
    for entry in parsed.get("scores", []):
        idx = int(entry["index"])
        if 0 <= idx < len(scores):
            scores[idx] = max(0.0, min(1.0, float(entry["score"])))
    return scores


async def rerank_candidates(
    query: str,
    candidates: Sequence[dict[str, Any]],
    *,
    mode: RerankerMode | None = None,
    top_k: int | None = None,
    official_weight: float | None = None,
    supplement_weight: float | None = None,
    route_session: AsyncSession | None = None,
) -> dict[str, Any]:
    """Rerank retrieved pages/chunks and return detailed before/after telemetry."""
    started = time.perf_counter()
    settings = get_settings()
    requested_mode: str = (
        mode if mode is not None else getattr(settings, "rag_reranker_mode", "lexical_cross")
    )
    if requested_mode not in {"off", "lexical_cross", "llm", "http"}:
        requested_mode = "lexical_cross"

    prepared: list[dict[str, Any]] = []
    for idx, item in enumerate(candidates, start=1):
        row = dict(item)
        st = normalize_source_type(row.get("source_type"))
        weight = source_type_weight(
            st, official_weight=official_weight, supplement_weight=supplement_weight
        )
        base_score = float(row.get("score") or 0.0)
        row["source_type"] = st
        row["source_label_fa"] = source_type_label_fa(st)
        row["source_weight"] = round(weight, 4)
        row["pre_weight_score"] = round(float(row.get("pre_weight_score", base_score)), 6)
        row["rank_before"] = idx
        row["score_before"] = round(base_score, 6)
        prepared.append(row)

    if not prepared:
        return {
            "items": [],
            "requested_mode": requested_mode,
            "mode_used": requested_mode,
            "fallback_used": False,
            "fallback_reason": None,
            "latency_ms": 0,
        }

    limit = top_k if (top_k is not None and top_k > 0) else len(prepared)
    if requested_mode == "off":
        out = prepared[:limit]
        for r_idx, row in enumerate(out, start=1):
            row["rank_after"] = r_idx
            row["rank_delta"] = row["rank_before"] - r_idx
            row["rerank_score"] = row["score_before"]
        return {
            "items": out,
            "requested_mode": "off",
            "mode_used": "off",
            "fallback_used": False,
            "fallback_reason": None,
            "latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
        }

    mode_used = requested_mode
    fallback_used = False
    fallback_reason: str | None = None
    external_scores: list[float] | None = None
    doc_texts = [
        str(r.get("content_markdown") or r.get("markdown_content") or "") for r in prepared
    ]

    if requested_mode == "http":
        rerank_url = getattr(settings, "rag_reranker_url", None)
        if not rerank_url:
            fallback_used = True
            fallback_reason = "RAG_RERANKER_URL پیکربندی نشده است؛ بازگشت خودکار به lexical_cross."
            mode_used = "lexical_cross"
        else:
            try:
                external_scores = await _call_http_reranker(
                    query,
                    doc_texts,
                    url=rerank_url,
                    model=str(getattr(settings, "rag_reranker_model", "BAAI/bge-reranker-v2-m3")),
                    api_key=getattr(settings, "rag_reranker_api_key", None),
                    timeout_s=float(getattr(settings, "rag_reranker_timeout_seconds", 8.0)),
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("http reranker failed (%s); falling back to lexical_cross", exc)
                fallback_used = True
                fallback_reason = f"خطای سرویس HTTP reranker ({type(exc).__name__})؛ بازگشت به lexical_cross."
                mode_used = "lexical_cross"

    elif requested_mode == "llm":
        try:
            external_scores = await _call_llm_reranker(
                query, doc_texts, session=route_session
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("llm reranker failed (%s); falling back to lexical_cross", exc)
            fallback_used = True
            fallback_reason = f"مسیر LLM reranker در دسترس نبود ({type(exc).__name__})؛ بازگشت به lexical_cross."
            mode_used = "lexical_cross"

    if external_scores is not None:
        for row, sc in zip(prepared, external_scores):
            weighted = round(float(sc) * float(row["source_weight"]), 6)
            row["rerank_score"] = weighted
            row["score"] = weighted
    else:
        terms = _query_terms(query)
        math_tokens = {
            m.casefold()
            for m in _MATH_TOKEN_RE.findall(query)
            if len(m) >= 2 or m in {"x", "y", "v", "a", "f", "m", "t", "e", "p", "n"}
        }
        norm_q = normalize_for_rag(query)
        intent_types = {
            ctype
            for ctype, words in _INTENT_KEYWORDS.items()
            if any(normalize_for_rag(w) in norm_q for w in words)
        }
        # Compute corpus-local IDF across candidate set
        n_docs = len(prepared)
        token_lists = [
            re.findall(
                r"[\w]+",
                str(r.get("normalized_text") or normalize_for_rag(str(r.get("content_markdown") or r.get("markdown_content") or ""))),
            )
            for r in prepared
        ]
        avg_len = sum(len(tl) for tl in token_lists) / max(1, n_docs)
        idf: dict[str, float] = {}
        for term in terms:
            df = sum(1 for tl in token_lists if term in tl)
            idf[term] = math.log((n_docs - df + 0.5) / (df + 0.5) + 1.0)

        for row in prepared:
            sc = _score_lexical_cross(
                query,
                terms,
                math_tokens,
                intent_types,
                row,
                idf=idf,
                avg_doc_len=avg_len,
            )
            row["rerank_score"] = sc
            row["score"] = sc

    prepared.sort(
        key=lambda r: (
            float(r.get("rerank_score") or 0.0),
            1 if r.get("source_type") == "official" else 0,
            -int(r["rank_before"]),
        ),
        reverse=True,
    )
    final_items = prepared[:limit]
    for r_idx, row in enumerate(final_items, start=1):
        row["rank_after"] = r_idx
        row["rank_delta"] = int(row["rank_before"]) - r_idx

    return {
        "items": final_items,
        "requested_mode": requested_mode,
        "mode_used": mode_used,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
    }
