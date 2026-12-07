"""Structure-aware Parent-Child textbook chunking service (Phase 6 — T6.1).

Splits textbook pages into hierarchical ``parent`` (section) and ``child`` chunks
without tearing apart display LaTeX formulas, Markdown tables, or Persian exercises,
and links child chunks to Phase 5 normalized bounding boxes (``extracted_formulas``,
``extracted_tables``, ``extracted_charts``) whenever available.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import math
import re
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.curriculum import Book, BookPage, PageStatus
from app.models.extraction import ExtractedChart, ExtractedFormula, ExtractedTable
from app.models.rag import DocumentChunk

_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_DIACRITICS_RE = re.compile(r"[\u064b-\u065f\u0670\u0640]")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")
_EXERCISE_START_RE = re.compile(
    r"^(?:\*\*|__)?\s*(?:تمرین|مثال|فعالیت|پرسش|خودآزمایی|فکر\s*کنید|آزمایش\s*کنید|مسئله|کار\s*در\s*کلاس|گفت[\u200c ]*و[\u200c ]*گو)\b",
    re.IGNORECASE,
)


def normalize_for_rag(text: str) -> str:
    """Normalize Persian/Arabic variants, digits, ZWNJ and diacritics for indexing & scoring."""
    if not text:
        return ""
    cleaned = (
        text.translate(_PERSIAN_DIGITS)
        .replace("ي", "ی")
        .replace("ك", "ک")
        .replace("ة", "ه")
        .replace("ؤ", "و")
        .replace("إ", "ا")
        .replace("أ", "ا")
        .replace("\u200c", " ")
    )
    cleaned = _DIACRITICS_RE.sub("", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip().casefold()


def estimate_tokens(text: str) -> int:
    """Deterministic lightweight token estimator (handles Persian & LaTeX safely)."""
    stripped = (text or "").strip()
    if not stripped:
        return 0
    return max(1, int(math.ceil(len(stripped) / 3.4)))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class DraftChildChunk:
    chunk_type: str  # text | formula | table | exercise | figure
    heading_path: str | None
    content_markdown: str
    bbox_json: dict[str, Any] | None = None


@dataclass
class DraftParentSection:
    heading_path: str | None
    children: list[DraftChildChunk] = field(default_factory=list)

    @property
    def combined_markdown(self) -> str:
        parts = [c.content_markdown.strip() for c in self.children if c.content_markdown.strip()]
        return "\n\n".join(parts)


def _split_long_text(text: str, *, max_chars: int, overlap_chars: int) -> list[str]:
    """Split prose only at paragraph/sentence boundaries with small overlap."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!؟?\n])\s+", cleaned)
        if s.strip()
    ]
    if len(sentences) <= 1:
        # Hard split respecting word boundaries
        words = cleaned.split()
        out: list[str] = []
        buf: list[str] = []
        cur = 0
        for w in words:
            if buf and cur + len(w) + 1 > max_chars:
                out.append(" ".join(buf))
                overlap_words: list[str] = []
                olen = 0
                for prev in reversed(buf):
                    if olen + len(prev) + 1 > overlap_chars:
                        break
                    overlap_words.insert(0, prev)
                    olen += len(prev) + 1
                buf = overlap_words
                cur = sum(len(x) + 1 for x in buf)
            buf.append(w)
            cur += len(w) + 1
        if buf:
            out.append(" ".join(buf))
        return out

    chunks: list[str] = []
    cur_parts: list[str] = []
    cur_len = 0
    for sent in sentences:
        if cur_parts and cur_len + len(sent) + 1 > max_chars:
            chunks.append(" ".join(cur_parts))
            # Retain trailing sentence(s) up to overlap_chars
            tail: list[str] = []
            tlen = 0
            for prev in reversed(cur_parts):
                if tlen + len(prev) + 1 > overlap_chars:
                    break
                tail.insert(0, prev)
                tlen += len(prev) + 1
            cur_parts = tail
            cur_len = sum(len(x) + 1 for x in cur_parts)
        cur_parts.append(sent)
        cur_len += len(sent) + 1
    if cur_parts:
        chunks.append(" ".join(cur_parts))
    return chunks


def _match_bbox(
    content: str,
    pool: list[tuple[str, dict[str, Any] | None]],
) -> dict[str, Any] | None:
    if not pool:
        return None
    norm_content = normalize_for_rag(content)
    best_score = 0
    best_bbox: dict[str, Any] | None = None
    for probe, bbox in pool:
        if not bbox:
            continue
        norm_probe = normalize_for_rag(probe)
        if not norm_probe:
            continue
        if norm_probe in norm_content:
            return bbox
        tokens = [t for t in norm_probe.split() if len(t) >= 2][:6]
        score = sum(1 for tok in tokens if tok in norm_content)
        if score > best_score:
            best_score = score
            best_bbox = bbox
    return best_bbox if best_score > 0 else None


def chunk_page_markdown(
    markdown: str,
    *,
    chapter_title: str | None = None,
    visual_elements: list[dict[str, Any]] | None = None,
    formula_bboxes: list[tuple[str, dict[str, Any] | None]] | None = None,
    table_bboxes: list[tuple[str, dict[str, Any] | None]] | None = None,
    chart_bboxes: list[tuple[str, dict[str, Any] | None]] | None = None,
    max_chars: int = 900,
    overlap_chars: int = 120,
) -> list[DraftParentSection]:
    """Parse one page into structure-aware ``DraftParentSection`` -> ``DraftChildChunk`` trees.

    Invariants preserved:
    - Display math blocks (``$$...$$``, ``\\[...\\]``) stay atomic in ``formula`` chunks.
    - Markdown pipe tables stay atomic in ``table`` chunks.
    - Persian exercises/examples/activities stay grouped in ``exercise`` chunks.
    - Visual/figure descriptions become ``figure`` chunks linked to chart bboxes.
    """
    lines = (markdown or "").splitlines()
    heading_stack: list[tuple[int, str]] = []
    default_heading = (chapter_title or "").strip() or None

    def _current_heading_path() -> str | None:
        if heading_stack:
            return " > ".join(title for _lvl, title in heading_stack)[:512]
        return default_heading[:512] if default_heading else None

    sections: list[DraftParentSection] = [DraftParentSection(heading_path=_current_heading_path())]
    prose_buf: list[str] = []

    def _flush_prose() -> None:
        nonlocal prose_buf
        text = "\n".join(prose_buf).strip()
        prose_buf = []
        if not text:
            return
        hpath = _current_heading_path()
        for piece in _split_long_text(text, max_chars=max_chars, overlap_chars=overlap_chars):
            # Attach formula bbox if inline math is present and matched
            bbox = (
                _match_bbox(piece, formula_bboxes or [])
                if ("$" in piece or "\\(" in piece)
                else None
            )
            sections[-1].children.append(
                DraftChildChunk(
                    chunk_type="text",
                    heading_path=hpath,
                    content_markdown=piece,
                    bbox_json=bbox,
                )
            )

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Blank line ends accumulated prose paragraph safely
        if not stripped:
            if prose_buf and sum(len(x) + 1 for x in prose_buf) >= int(max_chars * 0.65):
                _flush_prose()
            elif prose_buf and prose_buf[-1] != "":
                prose_buf.append("")
            i += 1
            continue

        # 1. Markdown heading -> starts a new parent section
        hm = _HEADING_RE.match(stripped)
        if hm:
            _flush_prose()
            level = len(hm.group(1))
            title = hm.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
            hpath = _current_heading_path()
            if sections[-1].children:
                sections.append(DraftParentSection(heading_path=hpath))
            else:
                sections[-1].heading_path = hpath
            prose_buf.append(stripped)
            i += 1
            continue

        # 2. Atomic display formula block: $$ ... $$ or \[ ... \]
        if stripped.startswith("$$") or stripped.startswith(r"\["):
            _flush_prose()
            delim_close = "$$" if stripped.startswith("$$") else r"\]"
            block_lines = [line]
            single_line_closed = (
                (delim_close == "$$" and len(stripped) > 2 and stripped.endswith("$$"))
                or (delim_close == r"\]" and stripped.endswith(r"\]") and len(stripped) > 2)
            )
            i += 1
            if not single_line_closed:
                while i < n:
                    block_lines.append(lines[i])
                    if delim_close in lines[i]:
                        i += 1
                        break
                    i += 1
            block_md = "\n".join(block_lines).strip()
            sections[-1].children.append(
                DraftChildChunk(
                    chunk_type="formula",
                    heading_path=_current_heading_path(),
                    content_markdown=block_md,
                    bbox_json=_match_bbox(block_md, formula_bboxes or []),
                )
            )
            continue

        # 3. Atomic Markdown pipe table
        if "|" in line and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1]):
            # Pull immediate previous caption line ("جدول ۱: ...") if present
            caption_line = ""
            if prose_buf:
                last_non_empty = prose_buf[-1].strip()
                if last_non_empty.startswith(("جدول", "**جدول")):
                    caption_line = prose_buf.pop().strip()
            _flush_prose()
            tbl_lines = [caption_line] if caption_line else []
            tbl_lines.extend([line, lines[i + 1]])
            i += 2
            while i < n and lines[i].strip() and "|" in lines[i]:
                if _TABLE_SEP_RE.match(lines[i]):
                    break
                tbl_lines.append(lines[i])
                i += 1
            tbl_md = "\n".join(tbl_lines).strip()
            sections[-1].children.append(
                DraftChildChunk(
                    chunk_type="table",
                    heading_path=_current_heading_path(),
                    content_markdown=tbl_md,
                    bbox_json=_match_bbox(tbl_md, table_bboxes or []),
                )
            )
            continue

        # 4. Atomic Persian exercise / example / activity block
        if _EXERCISE_START_RE.match(stripped):
            _flush_prose()
            ex_lines = [line]
            i += 1
            while i < n:
                nxt = lines[i]
                nxt_s = nxt.strip()
                if not nxt_s:
                    # Keep sub-items inside same exercise (e.g. "الف)", "۱-", "- ")
                    if i + 1 < n and re.match(
                        r"^(?:[-*]|[ابپتثجچحخدذرزسشصضطظعغفقکگلمنوهی]\)|[۰-۹0-9]+[).\-]|پاسخ|حل)",
                        lines[i + 1].strip(),
                    ):
                        ex_lines.append("")
                        i += 1
                        continue
                    break
                if _HEADING_RE.match(nxt_s) or _EXERCISE_START_RE.match(nxt_s):
                    break
                if "|" in nxt and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1]):
                    break
                ex_lines.append(nxt)
                if sum(len(x) + 1 for x in ex_lines) > max_chars * 2:
                    i += 1
                    break
                i += 1
            ex_md = "\n".join(ex_lines).strip()
            sections[-1].children.append(
                DraftChildChunk(
                    chunk_type="exercise",
                    heading_path=_current_heading_path(),
                    content_markdown=ex_md,
                    bbox_json=_match_bbox(ex_md, formula_bboxes or []),
                )
            )
            continue

        prose_buf.append(line)
        i += 1

    _flush_prose()

    # 5. Structured figure / chart descriptions from visual_elements
    for idx, ve in enumerate(visual_elements or [], start=1):
        if not isinstance(ve, dict):
            continue
        label = str(ve.get("label") or f"شکل {idx}").strip()
        kind = str(ve.get("type") or "figure").strip()
        desc = str(ve.get("scientific_description") or ve.get("description") or "").strip()
        if not desc and not label:
            continue
        fig_md = f"**{label}** ({kind}): {desc}".strip(": ")
        bbox = ve.get("bbox") if isinstance(ve.get("bbox"), dict) else None
        if bbox is None:
            bbox = _match_bbox(f"{label} {desc}", chart_bboxes or [])
        if bbox is None and chart_bboxes and idx - 1 < len(chart_bboxes):
            bbox = chart_bboxes[idx - 1][1]
        sections[-1].children.append(
            DraftChildChunk(
                chunk_type="figure",
                heading_path=_current_heading_path(),
                content_markdown=fig_md,
                bbox_json=bbox,
            )
        )

    return [sec for sec in sections if sec.children]


async def rebuild_book_chunks(
    session: AsyncSession,
    *,
    book_id: int,
    start_page: int | None = None,
    end_page: int | None = None,
    only_approved_pages: bool = False,
    max_chars: int | None = None,
    overlap_chars: int | None = None,
) -> dict[str, Any]:
    """Rebuild Parent-Child ``document_chunks`` rows for a textbook edition idempotently."""
    book = await session.get(Book, book_id)
    if book is None:
        raise ValueError("کتاب یافت نشد.")

    settings = get_settings()
    eff_max = int(max_chars if max_chars is not None else getattr(settings, "rag_chunk_max_chars", 900))
    eff_overlap = int(
        overlap_chars if overlap_chars is not None else getattr(settings, "rag_chunk_overlap_chars", 120)
    )
    eff_max = max(200, min(4000, eff_max))
    eff_overlap = max(0, min(eff_max // 2, eff_overlap))
    source_type = (getattr(book, "source_type", None) or "official").strip().lower()
    if source_type not in {"official", "supplement"}:
        source_type = "official"

    stmt = (
        select(BookPage)
        .where(BookPage.book_id == book_id)
        .order_by(BookPage.pdf_page_index.asc())
    )
    if start_page is not None:
        stmt = stmt.where(BookPage.pdf_page_index >= start_page)
    if end_page is not None:
        stmt = stmt.where(BookPage.pdf_page_index <= end_page)
    if only_approved_pages:
        stmt = stmt.where(BookPage.status == PageStatus.done)
    pages = (await session.scalars(stmt)).all()

    # Load Phase 5 extracted bboxes in bulk (3 queries total — zero N+1)
    f_rows = (
        await session.scalars(
            select(ExtractedFormula).where(ExtractedFormula.book_id == book_id)
        )
    ).all()
    t_rows = (
        await session.scalars(
            select(ExtractedTable).where(ExtractedTable.book_id == book_id)
        )
    ).all()
    c_rows = (
        await session.scalars(
            select(ExtractedChart).where(ExtractedChart.book_id == book_id)
        )
    ).all()

    formula_map: dict[int, list[tuple[str, dict[str, Any] | None]]] = {}
    for r in f_rows:
        formula_map.setdefault(r.pdf_page_index, []).append((r.latex, r.bbox_json))
    table_map: dict[int, list[tuple[str, dict[str, Any] | None]]] = {}
    for r in t_rows:
        probe = " ".join([r.caption or "", *(r.headers_json or [])[:4]]).strip()
        table_map.setdefault(r.pdf_page_index, []).append((probe, r.bbox_json))
    chart_map: dict[int, list[tuple[str, dict[str, Any] | None]]] = {}
    for r in c_rows:
        probe = f"{r.title or ''} {r.description_fa or ''}".strip()
        chart_map.setdefault(r.pdf_page_index, []).append((probe, r.bbox_json))

    # Delete child chunks before parent chunks for SQLite/PG FK consistency
    for lvl in ("child", "parent"):
        del_stmt = delete(DocumentChunk).where(
            DocumentChunk.book_id == book_id,
            DocumentChunk.chunk_level == lvl,
        )
        if start_page is not None:
            del_stmt = del_stmt.where(DocumentChunk.pdf_page_index >= start_page)
        if end_page is not None:
            del_stmt = del_stmt.where(DocumentChunk.pdf_page_index <= end_page)
        await session.execute(del_stmt)

    now = datetime.now(timezone.utc)
    parent_count = 0
    child_count = 0
    type_counts: dict[str, int] = {}
    bbox_linked = 0

    for page in pages:
        ve = page.visual_elements if isinstance(page.visual_elements, list) else []
        sections = chunk_page_markdown(
            page.markdown_content or "",
            chapter_title=page.chapter_title,
            visual_elements=ve,
            formula_bboxes=formula_map.get(page.pdf_page_index),
            table_bboxes=table_map.get(page.pdf_page_index),
            chart_bboxes=chart_map.get(page.pdf_page_index),
            max_chars=eff_max,
            overlap_chars=eff_overlap,
        )
        seq = 0
        for p_idx, sec in enumerate(sections, start=1):
            parent_md = sec.combined_markdown
            if not parent_md:
                continue
            parent_row = DocumentChunk(
                book_id=book_id,
                book_page_id=page.id,
                parent_chunk_id=None,
                pdf_page_index=page.pdf_page_index,
                printed_page_number=page.printed_page_number,
                chapter_number=page.chapter_number,
                chapter_title=page.chapter_title,
                chunk_level="parent",
                chunk_type="section",
                chunk_index=p_idx,
                heading_path=sec.heading_path,
                content_markdown=parent_md,
                normalized_text=normalize_for_rag(
                    f"{sec.heading_path or ''} {parent_md}"
                ),
                token_estimate=estimate_tokens(parent_md),
                content_hash=_sha256(parent_md),
                bbox_json=None,
                source_type=source_type,
                created_at=now,
                updated_at=now,
            )
            session.add(parent_row)
            await session.flush()
            parent_count += 1

            for ch in sec.children:
                seq += 1
                if ch.bbox_json:
                    bbox_linked += 1
                type_counts[ch.chunk_type] = type_counts.get(ch.chunk_type, 0) + 1
                session.add(
                    DocumentChunk(
                        book_id=book_id,
                        book_page_id=page.id,
                        parent_chunk_id=parent_row.id,
                        pdf_page_index=page.pdf_page_index,
                        printed_page_number=page.printed_page_number,
                        chapter_number=page.chapter_number,
                        chapter_title=page.chapter_title,
                        chunk_level="child",
                        chunk_type=ch.chunk_type,
                        chunk_index=seq,
                        heading_path=ch.heading_path,
                        content_markdown=ch.content_markdown,
                        normalized_text=normalize_for_rag(
                            f"{ch.heading_path or ''} {ch.content_markdown}"
                        ),
                        token_estimate=estimate_tokens(ch.content_markdown),
                        content_hash=_sha256(ch.content_markdown),
                        bbox_json=ch.bbox_json,
                        source_type=source_type,
                        created_at=now,
                        updated_at=now,
                    )
                )
                child_count += 1

    await session.flush()
    return {
        "book_id": book_id,
        "source_type": source_type,
        "pages_processed": len(pages),
        "parent_chunks": parent_count,
        "child_chunks": child_count,
        "total_chunks": parent_count + child_count,
        "bbox_linked_chunks": bbox_linked,
        "chunk_types": type_counts,
        "max_chars": eff_max,
        "overlap_chars": eff_overlap,
    }


def serialize_chunk(row: DocumentChunk) -> dict[str, Any]:
    return {
        "id": row.id,
        "book_id": row.book_id,
        "book_page_id": row.book_page_id,
        "parent_chunk_id": row.parent_chunk_id,
        "pdf_page_index": row.pdf_page_index,
        "printed_page_number": row.printed_page_number,
        "chapter_number": row.chapter_number,
        "chapter_title": row.chapter_title,
        "chunk_level": row.chunk_level,
        "chunk_type": row.chunk_type,
        "chunk_index": row.chunk_index,
        "heading_path": row.heading_path,
        "content_markdown": row.content_markdown,
        "token_estimate": row.token_estimate,
        "content_hash": row.content_hash,
        "bbox": row.bbox_json,
        "source_type": row.source_type,
    }


async def list_book_chunks(
    session: AsyncSession,
    *,
    book_id: int,
    page_index: int | None = None,
    chunk_level: str | None = None,
    chunk_type: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    q = select(DocumentChunk).where(DocumentChunk.book_id == book_id)
    if page_index is not None:
        q = q.where(DocumentChunk.pdf_page_index == page_index)
    if chunk_level in {"parent", "child"}:
        q = q.where(DocumentChunk.chunk_level == chunk_level)
    if chunk_type in {"section", "text", "formula", "table", "exercise", "figure"}:
        q = q.where(DocumentChunk.chunk_type == chunk_type)

    total = int((await session.scalar(select(func.count()).select_from(q.subquery()))) or 0)
    rows = (
        await session.scalars(
            q.order_by(
                DocumentChunk.pdf_page_index.asc(),
                DocumentChunk.chunk_level.desc(),  # parent before child
                DocumentChunk.chunk_index.asc(),
            ).limit(max(1, min(500, limit)))
        )
    ).all()
    return {
        "book_id": book_id,
        "total": total,
        "items": [serialize_chunk(r) for r in rows],
    }
