"""General-purpose RAG Control Center service: Playground & Golden Benchmark (Phase 6 — T6.4).

Works across **every** textbook in the database (replacing hard-coded ``staging/physics3``
assumptions), guarantees strict ``book_id`` isolation (zero cross-book leakage), compares
before/after reranking live, and calculates honest Precision@k, Recall@k, HitRate@k & MRR
against persisted ``rag_benchmark_cases``.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
import re
import time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.curriculum import Book, BookPage, Grade, PageStatus
from app.models.rag import DocumentChunk, RagBenchmarkCase
from app.services.curriculum_access import PUBLISHED_CATALOG_STATUSES
from app.services.rag_chunking_service import normalize_for_rag
from app.services.rag_reranker_service import (
    RerankerMode,
    apply_source_type_weights,
    normalize_source_type,
    rerank_candidates,
    source_type_label_fa,
)

_STOP = frozenset(
    {
        "از", "است", "این", "آن", "با", "بر", "برای", "به", "تا", "چه", "چرا",
        "چطور", "چگونه", "چیست", "دارد", "دارند", "در", "را", "شود", "شد",
        "می", "که", "کدام", "کند", "کنید", "و", "یا", "یعنی", "یک",
    }
)


def _baseline_terms(query: str) -> list[str]:
    norm = normalize_for_rag(query)
    toks = re.findall(r"[\w]+", norm)
    filtered = [t for t in toks if len(t) > 1 and t not in _STOP]
    return list(dict.fromkeys(filtered or toks))


def _baseline_overlap_score(terms: list[str], normalized_text: str) -> float:
    """Simple unweighted term-frequency overlap (models pre-rerank lexical/RRF baseline)."""
    if not terms or not normalized_text:
        return 0.0
    hits = 0
    for term in terms:
        if term in normalized_text:
            hits += 1
    if hits == 0:
        return 0.0
    # Slight raw-count weighting like plain TF without phrase/proximity/IDF
    raw_tf = sum(min(5, normalized_text.count(term)) for term in terms)
    return round((hits / len(terms)) * 0.6 + min(1.0, raw_tf / (len(terms) * 4.0)) * 0.4, 6)


async def get_rag_overview(session: AsyncSession) -> dict[str, Any]:
    """Return real DB-backed chunk coverage, source distribution & reranker config."""
    settings = get_settings()
    books_rows = (
        await session.execute(
            select(Book, Grade.number)
            .outerjoin(Grade, Book.grade_id == Grade.id)
            .order_by(Book.id.asc())
        )
    ).all()

    chunk_stats_rows = (
        await session.execute(
            select(
                DocumentChunk.book_id,
                DocumentChunk.chunk_level,
                func.count(DocumentChunk.id),
            ).group_by(DocumentChunk.book_id, DocumentChunk.chunk_level)
        )
    ).all()

    by_book_chunks: dict[int, dict[str, int]] = {}
    total_parents = 0
    total_children = 0
    for bid, lvl, cnt in chunk_stats_rows:
        c = int(cnt or 0)
        entry = by_book_chunks.setdefault(int(bid), {"parent": 0, "child": 0})
        if lvl == "parent":
            entry["parent"] += c
            total_parents += c
        else:
            entry["child"] += c
            total_children += c

    type_rows = (
        await session.execute(
            select(DocumentChunk.chunk_type, func.count(DocumentChunk.id))
            .where(DocumentChunk.chunk_level == "child")
            .group_by(DocumentChunk.chunk_type)
        )
    ).all()
    chunk_types = {str(t): int(c or 0) for t, c in type_rows}

    bbox_count = int(
        (
            await session.scalar(
                select(func.count(DocumentChunk.id)).where(
                    DocumentChunk.chunk_level == "child",
                    DocumentChunk.bbox_json.is_not(None),
                )
            )
        )
        or 0
    )

    page_counts_rows = (
        await session.execute(
            select(BookPage.book_id, func.count(BookPage.id)).group_by(BookPage.book_id)
        )
    ).all()
    pages_by_book = {int(bid): int(cnt or 0) for bid, cnt in page_counts_rows}

    bench_count = int(
        (
            await session.scalar(
                select(func.count(RagBenchmarkCase.id)).where(
                    RagBenchmarkCase.is_active.is_(True)
                )
            )
        )
        or 0
    )

    books_summary: list[dict[str, Any]] = []
    official_books = 0
    supplement_books = 0
    chunked_books = 0
    for book, grade_num in books_rows:
        st = normalize_source_type(getattr(book, "source_type", "official"))
        if st == "supplement":
            supplement_books += 1
        else:
            official_books += 1
        bc = by_book_chunks.get(book.id, {"parent": 0, "child": 0})
        if bc["child"] > 0 or bc["parent"] > 0:
            chunked_books += 1
        books_summary.append(
            {
                "id": book.id,
                "title": book.title,
                "grade_number": grade_num,
                "status": book.status.value if hasattr(book.status, "value") else str(book.status),
                "catalog_status": book.catalog_status,
                "source_type": st,
                "source_label_fa": source_type_label_fa(st),
                "pages_count": pages_by_book.get(book.id, 0),
                "parent_chunks": bc["parent"],
                "child_chunks": bc["child"],
                "is_chunked": bc["child"] > 0,
            }
        )

    return {
        "summary": {
            "total_books": len(books_rows),
            "chunked_books": chunked_books,
            "official_books": official_books,
            "supplement_books": supplement_books,
            "parent_chunks": total_parents,
            "child_chunks": total_children,
            "bbox_linked_chunks": bbox_count,
            "benchmark_cases": bench_count,
        },
        "chunk_types": chunk_types,
        "config": {
            "chunk_max_chars": int(getattr(settings, "rag_chunk_max_chars", 900)),
            "chunk_overlap_chars": int(getattr(settings, "rag_chunk_overlap_chars", 120)),
            "reranker_mode": str(getattr(settings, "rag_reranker_mode", "lexical_cross")),
            "reranker_model": str(getattr(settings, "rag_reranker_model", "BAAI/bge-reranker-v2-m3")),
            "reranker_http_configured": bool(getattr(settings, "rag_reranker_url", None)),
            "official_weight": float(getattr(settings, "rag_official_weight", 1.0)),
            "supplement_weight": float(getattr(settings, "rag_supplement_weight", 0.72)),
            "embedding_model": str(getattr(settings, "embedding_model", "BAAI/bge-m3")),
            "embedding_dimension": int(getattr(settings, "embedding_dimension", 1024)),
            "vector_backend": str(getattr(settings, "vector_backend", "qdrant")),
        },
        "books": books_summary,
    }


async def search_chunks_scoped(
    session: AsyncSession,
    query: str,
    *,
    book_ids: Sequence[int],
    chapter_numbers: Sequence[int] | None = None,
    include_unapproved: bool = False,
    candidate_limit: int = 30,
    official_weight: float | None = None,
    supplement_weight: float | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Strictly book-scoped sub-page retrieval with transparent page fallback."""
    scoped_ids = sorted({int(bid) for bid in book_ids})
    if not scoped_ids:
        raise ValueError("حداقل یک کتاب برای جستجو انتخاب کنید.")

    books_stmt = (
        select(Book, Grade.number)
        .outerjoin(Grade, Book.grade_id == Grade.id)
        .where(Book.id.in_(scoped_ids))
    )
    if not include_unapproved:
        books_stmt = books_stmt.where(Book.catalog_status.in_(PUBLISHED_CATALOG_STATUSES))
    book_rows = (await session.execute(books_stmt)).all()
    allowed_books: dict[int, tuple[Book, int | None]] = {
        int(b.id): (b, g) for b, g in book_rows
    }
    if not allowed_books:
        return [], {"mode": "empty", "chunked_book_ids": [], "page_fallback_book_ids": []}

    allowed_ids = sorted(allowed_books.keys())
    terms = _baseline_terms(query)
    ch_set = {int(c) for c in (chapter_numbers or [])} or None

    # Identify which allowed books already have child chunks
    chunked_ids_raw = (
        await session.scalars(
            select(DocumentChunk.book_id)
            .where(
                DocumentChunk.book_id.in_(allowed_ids),
                DocumentChunk.chunk_level == "child",
            )
            .distinct()
        )
    ).all()
    chunked_ids = sorted({int(bid) for bid in chunked_ids_raw})
    fallback_ids = sorted(set(allowed_ids) - set(chunked_ids))

    candidates: list[dict[str, Any]] = []

    if chunked_ids:
        c_stmt = select(DocumentChunk).where(
            DocumentChunk.book_id.in_(chunked_ids),
            DocumentChunk.chunk_level == "child",
        )
        if ch_set:
            c_stmt = c_stmt.where(DocumentChunk.chapter_number.in_(ch_set))
        if not include_unapproved:
            c_stmt = c_stmt.join(BookPage, DocumentChunk.book_page_id == BookPage.id).where(
                BookPage.status == PageStatus.done
            )
        chunk_rows = (await session.scalars(c_stmt)).all()

        scored_chunks: list[tuple[float, DocumentChunk]] = []
        for ch in chunk_rows:
            norm = ch.normalized_text or normalize_for_rag(ch.content_markdown)
            sc = _baseline_overlap_score(terms, norm)
            if sc > 0:
                scored_chunks.append((sc, ch))
        scored_chunks.sort(key=lambda pair: (pair[0], -pair[1].pdf_page_index), reverse=True)
        top_chunks = scored_chunks[:candidate_limit]

        parent_ids = sorted({ch.parent_chunk_id for _s, ch in top_chunks if ch.parent_chunk_id})
        parent_map: dict[int, str] = {}
        if parent_ids:
            p_rows = (
                await session.scalars(
                    select(DocumentChunk).where(DocumentChunk.id.in_(parent_ids))
                )
            ).all()
            parent_map = {p.id: p.content_markdown[:500] for p in p_rows}

        for sc, ch in top_chunks:
            book_obj, grade_num = allowed_books[ch.book_id]
            st = normalize_source_type(getattr(book_obj, "source_type", ch.source_type))
            candidates.append(
                {
                    "id": f"chunk:{ch.id}",
                    "chunk_id": ch.id,
                    "parent_chunk_id": ch.parent_chunk_id,
                    "book_id": ch.book_id,
                    "book_title": book_obj.title,
                    "grade_number": grade_num,
                    "pdf_page_index": ch.pdf_page_index,
                    "printed_page_number": ch.printed_page_number,
                    "chapter_number": ch.chapter_number,
                    "chapter_title": ch.chapter_title,
                    "chunk_type": ch.chunk_type,
                    "heading_path": ch.heading_path,
                    "content_markdown": ch.content_markdown,
                    "normalized_text": ch.normalized_text,
                    "parent_excerpt": parent_map.get(ch.parent_chunk_id or -1),
                    "bbox": ch.bbox_json,
                    "token_estimate": ch.token_estimate,
                    "source_type": st,
                    "source_label_fa": source_type_label_fa(st),
                    "granularity": "chunk",
                    "score": sc,
                }
            )

    if fallback_ids:
        p_stmt = select(BookPage).where(BookPage.book_id.in_(fallback_ids))
        if ch_set:
            p_stmt = p_stmt.where(BookPage.chapter_number.in_(ch_set))
        if not include_unapproved:
            p_stmt = p_stmt.where(BookPage.status == PageStatus.done)
        page_rows = (await session.scalars(p_stmt)).all()
        for pg in page_rows:
            norm = normalize_for_rag(f"{pg.chapter_title or ''} {pg.markdown_content or ''}")
            sc = _baseline_overlap_score(terms, norm)
            if sc <= 0:
                continue
            book_obj, grade_num = allowed_books[pg.book_id]
            st = normalize_source_type(getattr(book_obj, "source_type", "official"))
            candidates.append(
                {
                    "id": f"page:{pg.id}",
                    "chunk_id": None,
                    "parent_chunk_id": None,
                    "book_id": pg.book_id,
                    "book_title": book_obj.title,
                    "grade_number": grade_num,
                    "pdf_page_index": pg.pdf_page_index,
                    "printed_page_number": pg.printed_page_number,
                    "chapter_number": pg.chapter_number,
                    "chapter_title": pg.chapter_title,
                    "chunk_type": "page",
                    "heading_path": pg.chapter_title,
                    "content_markdown": (pg.markdown_content or "")[:1200],
                    "normalized_text": norm,
                    "parent_excerpt": None,
                    "bbox": None,
                    "token_estimate": max(1, len((pg.markdown_content or "").strip()) // 4),
                    "source_type": st,
                    "source_label_fa": source_type_label_fa(st),
                    "granularity": "page_fallback",
                    "score": sc,
                }
            )

    weighted = apply_source_type_weights(
        candidates,
        official_weight=official_weight,
        supplement_weight=supplement_weight,
    )[:candidate_limit]

    meta = {
        "mode": "chunk" if (chunked_ids and not fallback_ids) else ("mixed" if chunked_ids else "page_fallback"),
        "chunked_book_ids": chunked_ids,
        "page_fallback_book_ids": fallback_ids,
        "fallback_to_pages": bool(fallback_ids),
    }
    return weighted, meta


def _strip_internal(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k != "normalized_text"}


async def run_rag_playground(
    session: AsyncSession,
    *,
    query: str,
    book_ids: Sequence[int],
    top_k: int = 5,
    reranker_mode: RerankerMode = "lexical_cross",
    chapter_numbers: Sequence[int] | None = None,
    include_unapproved: bool = True,
    official_weight: float | None = None,
    supplement_weight: float | None = None,
) -> dict[str, Any]:
    """Run live scoped retrieval and compare ranking before vs after reranking."""
    cleaned = (query or "").strip()
    if not cleaned:
        raise ValueError("متن پرسش نمی‌تواند خالی باشد.")
    k = max(1, min(20, int(top_k)))
    started = time.perf_counter()

    candidates, coverage_meta = await search_chunks_scoped(
        session,
        cleaned,
        book_ids=book_ids,
        chapter_numbers=chapter_numbers,
        include_unapproved=include_unapproved,
        candidate_limit=max(24, k * 4),
        official_weight=official_weight,
        supplement_weight=supplement_weight,
    )

    before_items = []
    for idx, row in enumerate(candidates[:k], start=1):
        copy = _strip_internal(row)
        copy["rank"] = idx
        before_items.append(copy)

    reranked = await rerank_candidates(
        cleaned,
        candidates,
        mode=reranker_mode,
        top_k=k,
        official_weight=official_weight,
        supplement_weight=supplement_weight,
        route_session=session,
    )
    after_items = [_strip_internal(r) for r in reranked["items"]]

    rank_changes = sum(1 for r in after_items if int(r.get("rank_delta") or 0) != 0)
    src_dist = {"official": 0, "supplement": 0}
    for r in after_items:
        st = normalize_source_type(r.get("source_type"))
        src_dist[st] += 1

    return {
        "query": cleaned,
        "book_ids": sorted({int(b) for b in book_ids}),
        "top_k": k,
        "include_unapproved": include_unapproved,
        "total_candidates": len(candidates),
        "coverage": coverage_meta,
        "reranker": {
            "requested_mode": reranked["requested_mode"],
            "mode_used": reranked["mode_used"],
            "fallback_used": reranked["fallback_used"],
            "fallback_reason": reranked["fallback_reason"],
            "latency_ms": reranked["latency_ms"],
            "rank_changes": rank_changes,
        },
        "source_distribution": src_dist,
        "before_rerank": before_items,
        "after_rerank": after_items,
        "total_latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
    }


def serialize_benchmark_case(row: RagBenchmarkCase, book_title: str | None = None) -> dict[str, Any]:
    return {
        "id": row.id,
        "book_id": row.book_id,
        "book_title": book_title,
        "question": row.question,
        "expected_page_indices": list(row.expected_page_indices_json or []),
        "expected_printed_pages": list(row.expected_printed_pages_json or []),
        "expected_keywords": list(row.expected_keywords_json or []),
        "notes": row.notes,
        "is_active": row.is_active,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _dedupe_pages(items: Sequence[dict[str, Any]]) -> list[int]:
    seen: list[int] = []
    for item in items:
        p = int(item["pdf_page_index"])
        if p not in seen:
            seen.append(p)
    return seen


def _score_case(retrieved_pages: list[int], expected_pages: list[int], k: int) -> dict[str, float]:
    top_pages = retrieved_pages[:k]
    exp_set = set(expected_pages)
    if not exp_set:
        return {"precision_at_k": 0.0, "recall_at_k": 0.0, "hit": 0.0, "rr": 0.0}
    hits = sum(1 for p in top_pages if p in exp_set)
    rr = 0.0
    for rank, p in enumerate(top_pages, start=1):
        if p in exp_set:
            rr = 1.0 / rank
            break
    denom = max(1, min(k, len(top_pages)) if top_pages else k)
    return {
        "precision_at_k": round(hits / denom, 4),
        "recall_at_k": round(hits / len(exp_set), 4),
        "hit": 1.0 if hits > 0 else 0.0,
        "rr": round(rr, 4),
    }


async def run_golden_benchmark(
    session: AsyncSession,
    *,
    book_id: int | None = None,
    top_k: int = 5,
    reranker_mode: RerankerMode = "lexical_cross",
    include_unapproved: bool = True,
) -> dict[str, Any]:
    """Evaluate persisted golden benchmark cases before & after reranking (real P@k / R@k / MRR)."""
    k = max(1, min(20, int(top_k)))
    q = (
        select(RagBenchmarkCase, Book.title)
        .join(Book, RagBenchmarkCase.book_id == Book.id)
        .where(RagBenchmarkCase.is_active.is_(True))
        .order_by(RagBenchmarkCase.id.asc())
    )
    if book_id is not None:
        q = q.where(RagBenchmarkCase.book_id == book_id)
    rows = (await session.execute(q)).all()

    if not rows:
        return {
            "evaluated_cases": 0,
            "top_k": k,
            "reranker_mode": reranker_mode,
            "baseline": {"precision_at_k": 0.0, "recall_at_k": 0.0, "hit_rate_at_k": 0.0, "mrr": 0.0},
            "reranked": {"precision_at_k": 0.0, "recall_at_k": 0.0, "hit_rate_at_k": 0.0, "mrr": 0.0},
            "delta": {"precision_at_k": 0.0, "recall_at_k": 0.0, "hit_rate_at_k": 0.0, "mrr": 0.0},
            "cases": [],
            "ran_at": datetime.now(timezone.utc).isoformat(),
        }

    base_p = base_r = base_h = base_rr = 0.0
    re_p = re_r = re_h = re_rr = 0.0
    case_reports: list[dict[str, Any]] = []

    for case, book_title in rows:
        exp_pages = [int(p) for p in (case.expected_page_indices_json or [])]
        candidates, _meta = await search_chunks_scoped(
            session,
            case.question,
            book_ids=[case.book_id],
            include_unapproved=include_unapproved,
            candidate_limit=max(24, k * 4),
        )
        base_pages = _dedupe_pages(candidates)[:k]
        base_m = _score_case(base_pages, exp_pages, k)

        reranked = await rerank_candidates(
            case.question,
            candidates,
            mode=reranker_mode,
            top_k=max(k * 2, 10),
            route_session=session,
        )
        re_pages = _dedupe_pages(reranked["items"])[:k]
        re_m = _score_case(re_pages, exp_pages, k)

        base_p += base_m["precision_at_k"]
        base_r += base_m["recall_at_k"]
        base_h += base_m["hit"]
        base_rr += base_m["rr"]

        re_p += re_m["precision_at_k"]
        re_r += re_m["recall_at_k"]
        re_h += re_m["hit"]
        re_rr += re_m["rr"]

        case_reports.append(
            {
                "case_id": case.id,
                "book_id": case.book_id,
                "book_title": book_title,
                "question": case.question,
                "expected_pages": exp_pages,
                "baseline_pages": base_pages,
                "reranked_pages": re_pages,
                "baseline": base_m,
                "reranked": re_m,
                "delta_rr": round(re_m["rr"] - base_m["rr"], 4),
            }
        )

    n = len(rows)
    b_summary = {
        "precision_at_k": round(base_p / n, 4),
        "recall_at_k": round(base_r / n, 4),
        "hit_rate_at_k": round(base_h / n, 4),
        "mrr": round(base_rr / n, 4),
    }
    r_summary = {
        "precision_at_k": round(re_p / n, 4),
        "recall_at_k": round(re_r / n, 4),
        "hit_rate_at_k": round(re_h / n, 4),
        "mrr": round(re_rr / n, 4),
    }
    return {
        "evaluated_cases": n,
        "top_k": k,
        "reranker_mode": reranker_mode,
        "baseline": b_summary,
        "reranked": r_summary,
        "delta": {
            "precision_at_k": round(r_summary["precision_at_k"] - b_summary["precision_at_k"], 4),
            "recall_at_k": round(r_summary["recall_at_k"] - b_summary["recall_at_k"], 4),
            "hit_rate_at_k": round(r_summary["hit_rate_at_k"] - b_summary["hit_rate_at_k"], 4),
            "mrr": round(r_summary["mrr"] - b_summary["mrr"], 4),
        },
        "cases": case_reports,
        "ran_at": datetime.now(timezone.utc).isoformat(),
    }
