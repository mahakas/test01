"""Deterministic structured extraction of formulas, tables, charts & bboxes (Phase 5 — T5.3).

Extracts normalized JSON rows from ``book_pages`` (Markdown/LaTeX + ``visual_elements``)
and optionally enriches rows with real normalized bounding boxes from the book's PDF via
the isolated PDF worker (``app.services.pdf_isolated``). Zero external LLM calls required.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.curriculum import Book, BookPage
from app.models.extraction import ExtractedChart, ExtractedFormula, ExtractedTable
from app.services.pdf_isolated import isolated_extract_page_layout

_DISPLAY_DOLLAR_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
_DISPLAY_BRACKET_RE = re.compile(r"\\\[(.+?)\\\]", re.DOTALL)
_INLINE_DOLLAR_RE = re.compile(r"(?<!\\)(?<!\$)\$(?!\$)([^\n$]{1,240}?)(?<!\\)\$(?!\$)")
_INLINE_PAREN_RE = re.compile(r"\\\((.+?)\\\)")
_LATEX_CMD_RE = re.compile(r"\\[a-zA-Z]+")
_VAR_TOKEN_RE = re.compile(r"\b([a-zA-Z])\b")
_MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")
_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
_AXIS_X_RE = re.compile(r"محور\s*(?:افقی|x|ایکس)\s*[:：\-]?\s*([^\n،,.؛;]{2,60})", re.IGNORECASE)
_AXIS_Y_RE = re.compile(r"محور\s*(?:عمودی|y|ایگرگ)\s*[:：\-]?\s*([^\n،,.؛;]{2,60})", re.IGNORECASE)


def _extract_variables(latex: str) -> list[str]:
    stripped = _LATEX_CMD_RE.sub(" ", latex)
    found: list[str] = []
    for m in _VAR_TOKEN_RE.finditer(stripped):
        sym = m.group(1)
        if sym not in found:
            found.append(sym)
    return found[:16]


def parse_formulas_from_markdown(markdown: str) -> list[dict[str, Any]]:
    """Extract display & inline LaTeX formulas from Markdown in reading order."""
    if not markdown:
        return []
    hits: list[tuple[int, dict[str, Any]]] = []
    masked = markdown

    for regex in (_DISPLAY_DOLLAR_RE, _DISPLAY_BRACKET_RE):
        for m in regex.finditer(masked):
            body = m.group(1).strip()
            if not body:
                continue
            hits.append(
                (
                    m.start(),
                    {
                        "latex": body,
                        "raw_text": m.group(0).strip(),
                        "is_display": True,
                        "variables": _extract_variables(body),
                        "needs_review": True,
                    },
                )
            )
        masked = regex.sub(lambda match: " " * len(match.group(0)), masked)

    for regex in (_INLINE_DOLLAR_RE, _INLINE_PAREN_RE):
        for m in regex.finditer(masked):
            body = m.group(1).strip()
            if not body or re.fullmatch(r"\d+(?:[.,]\d+)?", body):
                continue
            hits.append(
                (
                    m.start(),
                    {
                        "latex": body,
                        "raw_text": m.group(0).strip(),
                        "is_display": False,
                        "variables": _extract_variables(body),
                        "needs_review": False,
                    },
                )
            )

    hits.sort(key=lambda pair: pair[0])
    return [item for _pos, item in hits]


def _split_md_row(line: str) -> list[str]:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    cells = re.split(r"(?<!\\)\|", text)
    return [c.replace("\\|", "|").strip() for c in cells]


def parse_tables_from_markdown(markdown: str) -> list[dict[str, Any]]:
    """Extract pipe-formatted Markdown tables into structured headers + rows JSON."""
    if not markdown or "|" not in markdown:
        return []
    lines = markdown.splitlines()
    tables: list[dict[str, Any]] = []
    i = 0
    while i + 1 < len(lines):
        header_line = lines[i]
        sep_line = lines[i + 1]
        if "|" in header_line and _MD_TABLE_SEP_RE.match(sep_line):
            caption: str | None = None
            if i > 0:
                prev = lines[i - 1].strip()
                if prev.startswith("#") or prev.startswith("جدول") or prev.startswith("**جدول"):
                    caption = prev.lstrip("#* ").rstrip("* :：")[:255] or None
            headers = _split_md_row(header_line)
            raw_lines = [header_line, sep_line]
            rows: list[list[str]] = []
            j = i + 2
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                if _MD_TABLE_SEP_RE.match(lines[j]):
                    break
                raw_lines.append(lines[j])
                cells = _split_md_row(lines[j])
                if len(cells) < len(headers):
                    cells.extend([""] * (len(headers) - len(cells)))
                rows.append(cells[: max(len(headers), len(cells))])
                j += 1
            col_count = max([len(headers), *(len(r) for r in rows)], default=0)
            if col_count > 0:
                tables.append(
                    {
                        "caption": caption,
                        "headers": headers,
                        "rows": rows,
                        "row_count": len(rows),
                        "col_count": col_count,
                        "markdown_source": "\n".join(raw_lines),
                    }
                )
            i = j
            continue
        i += 1
    return tables


def parse_charts_from_page(
    markdown: str, visual_elements: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """Extract charts, graphs, diagrams & figure records from visual metadata + Markdown images."""
    out: list[dict[str, Any]] = []
    for ve in visual_elements or []:
        if not isinstance(ve, dict):
            continue
        label = str(ve.get("label") or "").strip() or None
        raw_type = str(ve.get("type") or "figure").strip().lower()
        desc = str(ve.get("scientific_description") or ve.get("description") or "").strip()
        if any(k in raw_type for k in ("chart", "نمودار")):
            ctype = "chart"
        elif any(k in raw_type for k in ("graph", "منحنی")):
            ctype = "graph"
        elif any(k in raw_type for k in ("diagram", "دیاگرام", "مدار")):
            ctype = "diagram"
        elif raw_type in {"image", "photo", "picture"}:
            ctype = "image"
        else:
            ctype = "figure"

        mx = _AXIS_X_RE.search(desc)
        my = _AXIS_Y_RE.search(desc)
        bbox = ve.get("bbox") if isinstance(ve.get("bbox"), dict) else None
        series = ve.get("series") if isinstance(ve.get("series"), list) else []
        out.append(
            {
                "chart_type": ctype,
                "title": label,
                "x_axis_label": mx.group(1).strip() if mx else None,
                "y_axis_label": my.group(1).strip() if my else None,
                "series": series,
                "description_fa": desc,
                "bbox": bbox,
                "source_kind": "visual_element",
            }
        )

    # Also capture inline Markdown images not already listed in visual_elements
    existing_titles = {str(item.get("title") or "").strip() for item in out}
    for m in _MD_IMAGE_RE.finditer(markdown or ""):
        alt = m.group(1).strip() or "تصویر"
        src = m.group(2).strip()
        if alt in existing_titles:
            continue
        existing_titles.add(alt)
        ctype = "chart" if ("نمودار" in alt or "chart" in alt.lower()) else "image"
        out.append(
            {
                "chart_type": ctype,
                "title": alt[:255],
                "x_axis_label": None,
                "y_axis_label": None,
                "series": [],
                "description_fa": f"تصویر ارجاع‌شده: {src[:200]}",
                "bbox": None,
                "source_kind": "markdown_image",
            }
        )
    return out


def _match_text_bbox(needle: str, text_blocks: list[dict[str, Any]]) -> dict[str, Any] | None:
    tokens = [tok for tok in re.split(r"[\s\\{}$|=+-]+", needle) if len(tok) >= 2]
    if not tokens or not text_blocks:
        return None
    best_score = 0
    best_bbox: dict[str, Any] | None = None
    for blk in text_blocks:
        hay = str(blk.get("text") or "")
        score = sum(1 for tok in tokens[:8] if tok in hay)
        if score > best_score:
            best_score = score
            best_bbox = blk.get("bbox") if isinstance(blk.get("bbox"), dict) else None
    return best_bbox if best_score > 0 else None


async def extract_book_structured_artifacts(
    session: AsyncSession,
    *,
    book_id: int,
    start_page: int | None = None,
    end_page: int | None = None,
    replace: bool = True,
    attach_pdf_bboxes: bool = True,
    pages_override: list[BookPage] | None = None,
) -> dict[str, Any]:
    """Extract & persist formulas, tables, and charts for a book's pages."""
    book = await session.get(Book, book_id)
    if book is None:
        raise ValueError("کتاب یافت نشد.")

    if pages_override is not None:
        pages = list(pages_override)
    else:
        stmt = (
            select(BookPage)
            .where(BookPage.book_id == book_id)
            .order_by(BookPage.pdf_page_index.asc())
        )
        if start_page is not None:
            stmt = stmt.where(BookPage.pdf_page_index >= start_page)
        if end_page is not None:
            stmt = stmt.where(BookPage.pdf_page_index <= end_page)
        pages = (await session.scalars(stmt)).all()

    if replace:
        for model in (ExtractedFormula, ExtractedTable, ExtractedChart):
            del_stmt = delete(model).where(model.book_id == book_id)
            if start_page is not None:
                del_stmt = del_stmt.where(model.pdf_page_index >= start_page)
            if end_page is not None:
                del_stmt = del_stmt.where(model.pdf_page_index <= end_page)
            await session.execute(del_stmt)

    pdf_path = Path(book.pdf_file_path) if book.pdf_file_path else None
    has_pdf = bool(
        attach_pdf_bboxes
        and pdf_path is not None
        and pdf_path.suffix.lower() == ".pdf"
        and pdf_path.is_file()
    )

    now = datetime.now(timezone.utc)
    f_count = 0
    t_count = 0
    c_count = 0
    bbox_pages = 0

    for page in pages:
        md = page.markdown_content or ""
        ve = page.visual_elements if isinstance(page.visual_elements, list) else []
        formulas = parse_formulas_from_markdown(md)
        tables = parse_tables_from_markdown(md)
        charts = parse_charts_from_page(md, ve)

        text_blocks: list[dict[str, Any]] = []
        image_blocks: list[dict[str, Any]] = []
        if has_pdf and (formulas or tables or charts):
            try:
                layout = isolated_extract_page_layout(pdf_path, page_index=page.pdf_page_index)  # type: ignore[arg-type]
                text_blocks = list(layout.get("text_blocks") or [])
                image_blocks = list(layout.get("image_blocks") or [])
                if text_blocks or image_blocks:
                    bbox_pages += 1
            except Exception:  # noqa: BLE001 - layout enrichment is best-effort
                pass

        for seq, f in enumerate(formulas, start=1):
            bbox = _match_text_bbox(f["latex"], text_blocks)
            session.add(
                ExtractedFormula(
                    book_id=book_id,
                    book_page_id=page.id,
                    pdf_page_index=page.pdf_page_index,
                    sequence_index=seq,
                    latex=f["latex"],
                    raw_text=f["raw_text"],
                    is_display=bool(f["is_display"]),
                    variables_json=list(f["variables"]),
                    bbox_json=bbox,
                    confidence=1.0,
                    source_kind="markdown_latex",
                    needs_review=bool(f["needs_review"]),
                    created_at=now,
                    updated_at=now,
                )
            )
            f_count += 1

        for seq, tbl in enumerate(tables, start=1):
            probe = " ".join(tbl["headers"][:4])
            bbox = _match_text_bbox(probe, text_blocks)
            session.add(
                ExtractedTable(
                    book_id=book_id,
                    book_page_id=page.id,
                    pdf_page_index=page.pdf_page_index,
                    sequence_index=seq,
                    caption=tbl["caption"],
                    headers_json=list(tbl["headers"]),
                    rows_json=[list(r) for r in tbl["rows"]],
                    row_count=int(tbl["row_count"]),
                    col_count=int(tbl["col_count"]),
                    markdown_source=tbl["markdown_source"],
                    bbox_json=bbox,
                    confidence=1.0,
                    source_kind="markdown_table",
                    needs_review=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            t_count += 1

        for seq, ch in enumerate(charts, start=1):
            bbox = ch.get("bbox")
            if bbox is None and seq - 1 < len(image_blocks):
                bbox = image_blocks[seq - 1].get("bbox")
            session.add(
                ExtractedChart(
                    book_id=book_id,
                    book_page_id=page.id,
                    pdf_page_index=page.pdf_page_index,
                    sequence_index=seq,
                    chart_type=ch["chart_type"],
                    title=ch["title"],
                    x_axis_label=ch["x_axis_label"],
                    y_axis_label=ch["y_axis_label"],
                    series_json=list(ch["series"]),
                    description_fa=ch["description_fa"],
                    bbox_json=bbox,
                    confidence=1.0,
                    source_kind=ch["source_kind"],
                    needs_review=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            c_count += 1

    await session.flush()
    return {
        "book_id": book_id,
        "pages_scanned": len(pages),
        "formulas_count": f_count,
        "tables_count": t_count,
        "charts_count": c_count,
        "pdf_bbox_pages_matched": bbox_pages,
    }


def serialize_formula(row: ExtractedFormula) -> dict[str, Any]:
    return {
        "id": row.id,
        "book_id": row.book_id,
        "pdf_page_index": row.pdf_page_index,
        "sequence_index": row.sequence_index,
        "latex": row.latex,
        "raw_text": row.raw_text,
        "is_display": row.is_display,
        "label": row.label,
        "variables": list(row.variables_json or []),
        "bbox": row.bbox_json,
        "confidence": row.confidence,
        "source_kind": row.source_kind,
        "needs_review": row.needs_review,
    }


def serialize_table(row: ExtractedTable) -> dict[str, Any]:
    return {
        "id": row.id,
        "book_id": row.book_id,
        "pdf_page_index": row.pdf_page_index,
        "sequence_index": row.sequence_index,
        "caption": row.caption,
        "headers": list(row.headers_json or []),
        "rows": list(row.rows_json or []),
        "row_count": row.row_count,
        "col_count": row.col_count,
        "bbox": row.bbox_json,
        "confidence": row.confidence,
        "source_kind": row.source_kind,
        "needs_review": row.needs_review,
    }


def serialize_chart(row: ExtractedChart) -> dict[str, Any]:
    return {
        "id": row.id,
        "book_id": row.book_id,
        "pdf_page_index": row.pdf_page_index,
        "sequence_index": row.sequence_index,
        "chart_type": row.chart_type,
        "title": row.title,
        "x_axis_label": row.x_axis_label,
        "y_axis_label": row.y_axis_label,
        "series": list(row.series_json or []),
        "description_fa": row.description_fa,
        "bbox": row.bbox_json,
        "confidence": row.confidence,
        "source_kind": row.source_kind,
        "needs_review": row.needs_review,
    }


async def list_book_structured_artifacts(
    session: AsyncSession,
    *,
    book_id: int,
    page_index: int | None = None,
    kind: str = "all",
) -> dict[str, Any]:
    formulas: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    charts: list[dict[str, Any]] = []

    if kind in {"all", "formulas"}:
        q = select(ExtractedFormula).where(ExtractedFormula.book_id == book_id)
        if page_index is not None:
            q = q.where(ExtractedFormula.pdf_page_index == page_index)
        rows = (
            await session.scalars(
                q.order_by(ExtractedFormula.pdf_page_index.asc(), ExtractedFormula.sequence_index.asc())
            )
        ).all()
        formulas = [serialize_formula(r) for r in rows]

    if kind in {"all", "tables"}:
        q = select(ExtractedTable).where(ExtractedTable.book_id == book_id)
        if page_index is not None:
            q = q.where(ExtractedTable.pdf_page_index == page_index)
        rows = (
            await session.scalars(
                q.order_by(ExtractedTable.pdf_page_index.asc(), ExtractedTable.sequence_index.asc())
            )
        ).all()
        tables = [serialize_table(r) for r in rows]

    if kind in {"all", "charts"}:
        q = select(ExtractedChart).where(ExtractedChart.book_id == book_id)
        if page_index is not None:
            q = q.where(ExtractedChart.pdf_page_index == page_index)
        rows = (
            await session.scalars(
                q.order_by(ExtractedChart.pdf_page_index.asc(), ExtractedChart.sequence_index.asc())
            )
        ).all()
        charts = [serialize_chart(r) for r in rows]

    return {
        "book_id": book_id,
        "page_index": page_index,
        "summary": {
            "formulas": len(formulas),
            "tables": len(tables),
            "charts": len(charts),
        },
        "formulas": formulas,
        "tables": tables,
        "charts": charts,
    }
