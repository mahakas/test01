"""Parsers for structured textbook uploads: Markdown, JSON, HTML, Office (DOCX/PPTX/XLSX) & ZIP bundles."""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
import io
import json
from pathlib import Path, PurePosixPath
import re
from typing import Any, Literal
import zipfile

DocumentFormat = Literal["pdf", "markdown", "json", "html", "docx", "pptx", "xlsx", "zip"]

SUPPORTED_EXTENSIONS: dict[str, DocumentFormat] = {
    ".pdf": "pdf",
    ".md": "markdown",
    ".markdown": "markdown",
    ".json": "json",
    ".html": "html",
    ".htm": "html",
    ".docx": "docx",
    ".pptx": "pptx",
    ".xlsx": "xlsx",
    ".zip": "zip",
}

_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_PAGE_MARKER_RE = re.compile(
    r"(?:<!--\s*(?:page|صفحه)\s*:?\s*([^>]*?)-->|\f)",
    re.IGNORECASE,
)
_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)
_CHAPTER_HEADING_RE = re.compile(
    r"^\s{0,3}#{1,3}\s+(?:فصل\s*([۰-۹٠-٩\d]+)\s*[:：\-ـ]?\s*)?(.+?)\s*$",
    re.MULTILINE,
)
_MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
_HTML_PAGE_SPLIT_RE = re.compile(
    r"(?:<!--\s*(?:page|صفحه)\s*:?\s*([۰-۹٠-٩\d]+)\s*-->|<hr[^>]*class=[\"'][^\"']*page-break[^\"']*[\"'][^>]*>|<div[^>]*style=[\"'][^\"']*page-break-(?:before|after)\s*:\s*always[^\"']*[\"'][^>]*>(?:</div>)?)",
    re.IGNORECASE,
)


@dataclass
class ParsedPage:
    page_index: int
    printed_page_number: int | None = None
    chapter_number: int | None = None
    chapter_title: str | None = None
    markdown_content: str = ""
    visual_elements: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def detect_document_format(filename: str | None, content_type: str | None = None) -> DocumentFormat:
    """Resolve upload format from file extension or MIME content type."""
    if filename:
        suffix = Path(filename.strip()).suffix.lower()
        if suffix in SUPPORTED_EXTENSIONS:
            return SUPPORTED_EXTENSIONS[suffix]
    mime = (content_type or "").split(";")[0].strip().lower()
    mime_map: dict[str, DocumentFormat] = {
        "application/pdf": "pdf",
        "text/markdown": "markdown",
        "text/x-markdown": "markdown",
        "application/json": "json",
        "text/json": "json",
        "text/html": "html",
        "application/xhtml+xml": "html",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
        "application/zip": "zip",
        "application/x-zip-compressed": "zip",
    }
    if mime in mime_map:
        return mime_map[mime]
    raise ValueError(
        "فرمت فایل پشتیبانی نمی‌شود. فرمت‌های مجاز: PDF، Markdown (.md)، JSON (.json)، "
        "HTML (.html)، Word (.docx)، PowerPoint (.pptx)، Excel (.xlsx) و بستهٔ ZIP (.zip)"
    )


def _to_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip().translate(_PERSIAN_DIGITS)
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return None


def _unbalanced_dollars(markdown: str) -> str | None:
    unescaped = re.sub(r"\\\$", "", markdown)
    if unescaped.count("$") % 2 != 0:
        return "unbalanced $ delimiters in markdown"
    return None


def _extract_chapter_info(
    markdown: str,
    *,
    default_number: int | None = None,
    default_title: str | None = None,
) -> tuple[int | None, str | None]:
    match = _CHAPTER_HEADING_RE.search(markdown)
    if not match:
        return default_number, default_title
    chap_num = _to_int(match.group(1)) if match.group(1) else default_number
    chap_title = match.group(2).strip() if match.group(2) and match.group(2).strip() else default_title
    return chap_num, chap_title


def _chunk_long_markdown(text: str, max_chars: int = 3800) -> list[str]:
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return [cleaned] if cleaned else []

    # Prefer splitting right before top-level/second-level headings when available.
    sections = re.split(r"(?m)(?=^#{1,2}\s+)", cleaned)
    chunks: list[str] = []
    current = ""
    for section in sections:
        part = section.strip()
        if not part:
            continue
        if len(part) > max_chars:
            if current:
                chunks.append(current.strip())
                current = ""
            paragraphs = re.split(r"\n{2,}", part)
            buf = ""
            for para in paragraphs:
                para = para.strip()
                if not para:
                    continue
                if buf and len(buf) + len(para) + 2 > max_chars:
                    chunks.append(buf.strip())
                    buf = para
                else:
                    buf = f"{buf}\n\n{para}" if buf else para
            if buf:
                chunks.append(buf.strip())
            continue
        if current and len(current) + len(part) + 2 > max_chars:
            chunks.append(current.strip())
            current = part
        else:
            current = f"{current}\n\n{part}" if current else part
    if current:
        chunks.append(current.strip())
    return chunks


def _decode_utf8(raw_bytes: bytes, label: str) -> str:
    if not raw_bytes:
        raise ValueError(f"فایل {label} خالی است.")
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"فایل {label} باید با کدگذاری UTF-8 ذخیره شده باشد.") from exc
    if not text.strip():
        raise ValueError(f"فایل {label} خالی است.")
    return text


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        meta[k.strip().lower()] = v.strip().strip("\"'")
    return meta, text[match.end() :]


def _md_visuals(markdown: str) -> list[dict[str, str]]:
    visuals: list[dict[str, str]] = []
    for alt, src in _MD_IMAGE_RE.findall(markdown):
        desc = alt.strip() or src.strip()
        if desc:
            visuals.append(
                {
                    "label": alt.strip() or "تصویر",
                    "type": "image",
                    "scientific_description": desc,
                }
            )
    return visuals


def _parse_page_marker(raw_marker: str | None) -> tuple[int | None, int | None]:
    if not raw_marker:
        return None, None
    text = raw_marker.strip()
    simple = _to_int(text)
    if simple is not None:
        return simple, None
    printed_match = re.search(r"printed\s*=\s*([۰-۹٠-٩\d]+)", text, re.IGNORECASE)
    chapter_match = re.search(r"chapter\s*=\s*([۰-۹٠-٩\d]+)", text, re.IGNORECASE)
    printed_val = _to_int(printed_match.group(1)) if printed_match else None
    chapter_val = _to_int(chapter_match.group(1)) if chapter_match else None
    return printed_val, chapter_val


def parse_markdown_document(raw_bytes: bytes) -> list[ParsedPage]:
    """Parse a Markdown textbook file into one or more normalized `ParsedPage` entries."""
    raw_text = _decode_utf8(raw_bytes, "Markdown")
    meta, body = _parse_frontmatter(raw_text)
    body = body.strip()
    if not body:
        raise ValueError("فایل Markdown محتوای متنی ندارد.")

    carry_num = _to_int(meta.get("chapter_number") or meta.get("chapter"))
    carry_title = meta.get("chapter_title") or meta.get("title") or None
    base_printed = _to_int(meta.get("printed_page_number") or meta.get("page"))

    raw_segments: list[tuple[int | None, int | None, str]] = []
    if _PAGE_MARKER_RE.search(body):
        # Split while capturing optional explicit page numbers / metadata from markers.
        tokens = _PAGE_MARKER_RE.split(body)
        # tokens alternates: [text0, group1_or_None, text1, group2_or_None, ...]
        pending_printed: int | None = base_printed
        pending_chapter: int | None = carry_num
        for i in range(0, len(tokens), 2):
            seg = tokens[i].strip()
            if seg:
                raw_segments.append((pending_printed, pending_chapter, seg))
            if i + 1 < len(tokens):
                marker_printed, marker_chapter = _parse_page_marker(tokens[i + 1])
                pending_printed = marker_printed
                if marker_chapter is not None:
                    pending_chapter = marker_chapter
    else:
        chunks = _chunk_long_markdown(body)
        for idx, chunk in enumerate(chunks):
            printed = (base_printed + idx) if base_printed is not None else None
            raw_segments.append((printed, carry_num, chunk))

    if not raw_segments:
        raise ValueError("هیچ بخش متنی قابل‌استخراجی در فایل Markdown یافت نشد.")

    pages: list[ParsedPage] = []
    for idx, (printed_num, marker_chap, md_text) in enumerate(raw_segments, start=1):
        chap_num, chap_title = _extract_chapter_info(
            md_text,
            default_number=marker_chap if marker_chap is not None else carry_num,
            default_title=carry_title,
        )
        carry_num = chap_num
        carry_title = chap_title
        warnings: list[str] = []
        dollar_warn = _unbalanced_dollars(md_text)
        if dollar_warn:
            warnings.append(dollar_warn)
        pages.append(
            ParsedPage(
                page_index=idx,
                printed_page_number=printed_num,
                chapter_number=chap_num,
                chapter_title=chap_title,
                markdown_content=md_text,
                visual_elements=_md_visuals(md_text),
                warnings=warnings,
            )
        )
    return pages


def _normalize_visuals(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    result: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, dict):
            desc = str(item.get("scientific_description") or item.get("description") or "").strip()
            label = str(item.get("label") or "شکل").strip()
            kind = str(item.get("type") or "figure").strip()
            if desc or label:
                result.append(
                    {
                        "label": label,
                        "type": kind,
                        "scientific_description": desc or label,
                    }
                )
        elif isinstance(item, str) and item.strip():
            result.append(
                {"label": "شکل", "type": "figure", "scientific_description": item.strip()}
            )
    return result


def _extract_json_item_text(item: dict[str, Any]) -> str:
    for key in ("markdown_content", "markdown", "content", "text", "body"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for list_key in ("sections", "paragraphs", "blocks"):
        seq = item.get(list_key)
        if isinstance(seq, list):
            parts: list[str] = []
            for entry in seq:
                if isinstance(entry, str) and entry.strip():
                    parts.append(entry.strip())
                elif isinstance(entry, dict):
                    heading = str(entry.get("title") or entry.get("heading") or "").strip()
                    body = str(
                        entry.get("markdown_content")
                        or entry.get("markdown")
                        or entry.get("content")
                        or entry.get("text")
                        or ""
                    ).strip()
                    if heading and body:
                        parts.append(f"## {heading}\n\n{body}")
                    elif body:
                        parts.append(body)
                    elif heading:
                        parts.append(f"## {heading}")
            if parts:
                return "\n\n".join(parts)
    return ""


def _dict_to_markdown(data: dict[str, Any]) -> str:
    lines: list[str] = []
    for key, val in data.items():
        if val is None or val == "" or val == [] or val == {}:
            continue
        if isinstance(val, (str, int, float, bool)):
            lines.append(f"## {key}\n\n{val}")
        elif isinstance(val, list):
            rendered = "\n".join(
                f"- {json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else x}"
                for x in val
            )
            if rendered:
                lines.append(f"## {key}\n\n{rendered}")
        elif isinstance(val, dict):
            nested = "\n".join(f"- **{k}**: {v}" for k, v in val.items() if v is not None)
            if nested:
                lines.append(f"## {key}\n\n{nested}")
    return "\n\n".join(lines)


def parse_json_document(raw_bytes: bytes) -> list[ParsedPage]:
    """Parse a JSON textbook file into normalized `ParsedPage` entries."""
    raw_text = _decode_utf8(raw_bytes, "JSON")
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"فایل JSON معتبر نیست: {exc.msg}") from exc

    top_chap_num: int | None = None
    top_chap_title: str | None = None
    items: list[Any]

    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        top_chap_num = _to_int(data.get("chapter_number") or data.get("chapter"))
        raw_top_title = data.get("chapter_title") or data.get("title")
        top_chap_title = str(raw_top_title).strip() if isinstance(raw_top_title, str) and raw_top_title.strip() else None

        if isinstance(data.get("pages"), list):
            items = data["pages"]
        elif isinstance(data.get("chapters"), list):
            items = data["chapters"]
        elif isinstance(data.get("lessons"), list):
            items = data["lessons"]
        elif _extract_json_item_text(data):
            items = [data]
        else:
            fallback_md = _dict_to_markdown(data)
            items = [{"markdown_content": fallback_md}] if fallback_md else []
    else:
        raise ValueError("ساختار JSON باید آرایه‌ای از صفحات یا یک شیء JSON باشد.")

    pages: list[ParsedPage] = []
    used_indices: set[int] = set()
    carry_num = top_chap_num
    carry_title = top_chap_title

    for seq_idx, item in enumerate(items, start=1):
        if isinstance(item, str):
            md_text = item.strip()
            if not md_text:
                continue
            printed_num = None
            explicit_idx = seq_idx
            chap_num, chap_title = _extract_chapter_info(
                md_text, default_number=carry_num, default_title=carry_title
            )
            visuals = _md_visuals(md_text)
        elif isinstance(item, dict):
            md_text = _extract_json_item_text(item)
            if not md_text:
                continue
            printed_num = _to_int(
                item.get("printed_page_number")
                or item.get("page_number")
                or item.get("printed_page")
                or item.get("page")
            )
            candidate_idx = _to_int(
                item.get("pdf_page_index") or item.get("page_index") or item.get("index")
            )
            explicit_idx = (
                candidate_idx
                if candidate_idx is not None and candidate_idx > 0 and candidate_idx not in used_indices
                else len(pages) + 1
            )
            raw_chap_num = _to_int(item.get("chapter_number") or item.get("chapter"))
            raw_chap_title = (
                item.get("chapter_title")
                or item.get("chapter_name")
                or item.get("title")
                or item.get("heading")
            )
            chap_num, chap_title = _extract_chapter_info(
                md_text,
                default_number=raw_chap_num if raw_chap_num is not None else carry_num,
                default_title=(
                    str(raw_chap_title).strip()
                    if isinstance(raw_chap_title, str) and raw_chap_title.strip()
                    else carry_title
                ),
            )
            if raw_chap_num is not None:
                chap_num = raw_chap_num
            if isinstance(raw_chap_title, str) and raw_chap_title.strip():
                chap_title = raw_chap_title.strip()
            visuals = _normalize_visuals(item.get("visual_elements")) or _md_visuals(md_text)
        else:
            continue

        while explicit_idx in used_indices:
            explicit_idx += 1
        used_indices.add(explicit_idx)
        carry_num = chap_num
        carry_title = chap_title
        warnings: list[str] = []
        dollar_warn = _unbalanced_dollars(md_text)
        if dollar_warn:
            warnings.append(dollar_warn)
        pages.append(
            ParsedPage(
                page_index=explicit_idx,
                printed_page_number=printed_num,
                chapter_number=chap_num,
                chapter_title=chap_title,
                markdown_content=md_text,
                visual_elements=visuals,
                warnings=warnings,
            )
        )

    if not pages:
        raise ValueError("هیچ صفحهٔ دارای محتوای متنی در فایل JSON یافت نشد.")
    return pages


class _HtmlToMarkdownParser(HTMLParser):
    """Lightweight HTML -> Markdown converter preserving headings, lists, tables, and math."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.visuals: list[dict[str, str]] = []
        self.doc_title: str = ""
        self._skip_depth = 0
        self._in_title = False
        self._in_math_script = False
        self._math_display = False
        self._math_buf: list[str] = []
        self._in_pre = False
        self._list_stack: list[tuple[str, int]] = []
        self._in_tr = False
        self._table_rows: list[list[str]] = []
        self._current_row: list[str] = []
        self._cell_buf: list[str] | None = None

    def _emit(self, text: str) -> None:
        if self._cell_buf is not None:
            self._cell_buf.append(text)
        else:
            self.parts.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if t == "script":
            stype = attr_map.get("type", "").lower()
            if stype.startswith("math/tex"):
                self._in_math_script = True
                self._math_display = "mode=display" in stype
                self._math_buf = []
                return
            self._skip_depth += 1
            return

        if t in {"style", "noscript", "template", "svg"}:
            self._skip_depth += 1
            return

        if self._skip_depth > 0:
            return

        if t == "title":
            self._in_title = True
            return

        if t in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(t[1])
            self._emit(f"\n\n{'#' * level} ")
        elif t in {"p", "div", "section", "article", "header", "main", "blockquote"}:
            self._emit("\n\n> " if t == "blockquote" else "\n\n")
        elif t == "br":
            self._emit("\n")
        elif t == "hr":
            self._emit("\n\n---\n\n")
        elif t == "ul":
            self._list_stack.append(("ul", 0))
            self._emit("\n")
        elif t == "ol":
            self._list_stack.append(("ol", 0))
            self._emit("\n")
        elif t == "li":
            indent = "  " * max(0, len(self._list_stack) - 1)
            if self._list_stack and self._list_stack[-1][0] == "ol":
                kind, num = self._list_stack[-1]
                num += 1
                self._list_stack[-1] = (kind, num)
                self._emit(f"\n{indent}{num}. ")
            else:
                self._emit(f"\n{indent}- ")
        elif t in {"strong", "b"}:
            self._emit("**")
        elif t in {"em", "i"}:
            self._emit("*")
        elif t == "pre":
            self._in_pre = True
            self._emit("\n\n```\n")
        elif t == "code" and not self._in_pre:
            self._emit("`")
        elif t == "table":
            self._table_rows = []
        elif t == "tr":
            self._in_tr = True
            self._current_row = []
        elif t in {"th", "td"} and self._in_tr:
            self._cell_buf = []
        elif t == "img":
            alt = attr_map.get("alt", "").strip()
            title = attr_map.get("title", "").strip()
            desc = alt or title
            if desc:
                self.visuals.append(
                    {"label": alt or "تصویر", "type": "image", "scientific_description": desc}
                )
                self._emit(f"\n\n[تصویر: {desc}]\n\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "script" and self._in_math_script:
            expr = "".join(self._math_buf).strip()
            if expr:
                self._emit(f"\n$$\n{expr}\n$$\n" if self._math_display else f"${expr}$")
            self._in_math_script = False
            self._math_buf = []
            return

        if t in {"script", "style", "noscript", "template", "svg"}:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return

        if self._skip_depth > 0:
            return

        if t == "title":
            self._in_title = False
            return

        if t in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "section", "article", "blockquote"}:
            self._emit("\n\n")
        elif t in {"ul", "ol"}:
            if self._list_stack:
                self._list_stack.pop()
            self._emit("\n\n")
        elif t in {"strong", "b"}:
            self._emit("**")
        elif t in {"em", "i"}:
            self._emit("*")
        elif t == "pre":
            self._in_pre = False
            self._emit("\n```\n\n")
        elif t == "code" and not self._in_pre:
            self._emit("`")
        elif t in {"th", "td"} and self._cell_buf is not None:
            cell = " ".join("".join(self._cell_buf).split())
            self._current_row.append(cell)
            self._cell_buf = None
        elif t == "tr" and self._in_tr:
            if any(self._current_row):
                self._table_rows.append(self._current_row)
            self._in_tr = False
            self._current_row = []
        elif t == "table":
            if self._table_rows:
                cols = max(len(r) for r in self._table_rows)
                padded = [r + [""] * (cols - len(r)) for r in self._table_rows]
                lines = ["| " + " | ".join(padded[0]) + " |", "| " + " | ".join(["---"] * cols) + " |"]
                for row in padded[1:]:
                    lines.append("| " + " | ".join(row) + " |")
                self._emit("\n\n" + "\n".join(lines) + "\n\n")
            self._table_rows = []

    def handle_data(self, data: str) -> None:
        if self._in_math_script:
            self._math_buf.append(data)
            return
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.doc_title += data
            return
        if self._in_pre:
            self._emit(data)
        else:
            collapsed = re.sub(r"[ \t\r\n]+", " ", data)
            if collapsed:
                self._emit(collapsed)

    def markdown(self) -> str:
        raw = "".join(self.parts)
        lines = [line.rstrip() for line in raw.splitlines()]
        normalized = "\n".join(lines)
        normalized = re.sub(r"\n{3,}", "\n\n", normalized)
        return normalized.strip()


def _html_fragment_to_markdown(fragment: str) -> tuple[str, str, list[dict[str, str]]]:
    parser = _HtmlToMarkdownParser()
    parser.feed(fragment)
    parser.close()
    return parser.markdown(), parser.doc_title.strip(), parser.visuals


def parse_html_document(raw_bytes: bytes) -> list[ParsedPage]:
    """Parse an HTML textbook file into normalized `ParsedPage` entries."""
    raw_html = _decode_utf8(raw_bytes, "HTML")

    raw_segments: list[tuple[int | None, str, list[dict[str, str]], str]] = []
    if _HTML_PAGE_SPLIT_RE.search(raw_html):
        tokens = _HTML_PAGE_SPLIT_RE.split(raw_html)
        pending_printed: int | None = None
        fallback_title = ""
        for i in range(0, len(tokens), 2):
            frag = tokens[i].strip()
            if frag:
                md_text, doc_title, visuals = _html_fragment_to_markdown(frag)
                if doc_title and not fallback_title:
                    fallback_title = doc_title
                if md_text:
                    raw_segments.append((pending_printed, md_text, visuals, doc_title or fallback_title))
            if i + 1 < len(tokens):
                pending_printed = _to_int(tokens[i + 1])
    else:
        md_text, doc_title, visuals = _html_fragment_to_markdown(raw_html)
        if md_text:
            chunks = _chunk_long_markdown(md_text)
            for idx, chunk in enumerate(chunks):
                raw_segments.append((None, chunk, visuals if idx == 0 else [], doc_title))

    if not raw_segments:
        raise ValueError("هیچ محتوای متنی قابل‌استخراجی در فایل HTML یافت نشد.")

    carry_num: int | None = None
    carry_title: str | None = None
    pages: list[ParsedPage] = []
    for idx, (printed_num, md_text, visuals, doc_title) in enumerate(raw_segments, start=1):
        chap_num, chap_title = _extract_chapter_info(
            md_text,
            default_number=carry_num,
            default_title=carry_title or (doc_title or None),
        )
        carry_num = chap_num
        carry_title = chap_title
        warnings: list[str] = []
        dollar_warn = _unbalanced_dollars(md_text)
        if dollar_warn:
            warnings.append(dollar_warn)
        pages.append(
            ParsedPage(
                page_index=idx,
                printed_page_number=printed_num,
                chapter_number=chap_num,
                chapter_title=chap_title,
                markdown_content=md_text,
                visual_elements=visuals,
                warnings=warnings,
            )
        )
    return pages


def _parse_xml_safe(xml_bytes: bytes):
    """Parse OOXML safely using defusedxml (blocks XXE & billion-laughs XML bombs)."""
    try:
        from defusedxml import ElementTree as SafeET
    except ImportError as exc:  # pragma: no cover
        raise ValueError("پارسر امن XML در دسترس نیست.") from exc
    try:
        return SafeET.fromstring(xml_bytes)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"ساختار XML داخل فایل Office معتبر یا امن نیست: {type(exc).__name__}") from exc


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _escape_md_cell(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    return cleaned.replace("|", "\\|")


def _rows_to_markdown_table(rows: list[list[str]]) -> str:
    non_empty = [r for r in rows if any((cell or "").strip() for cell in r)]
    if not non_empty:
        return ""
    col_count = max(len(r) for r in non_empty)
    padded = [
        [_escape_md_cell(r[i] if i < len(r) else "") for i in range(col_count)]
        for r in non_empty
    ]
    header = padded[0]
    sep = ["---"] * col_count
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for body_row in padded[1:]:
        lines.append("| " + " | ".join(body_row) + " |")
    return "\n".join(lines)


def _omml_to_text(node: Any) -> str:
    """Convert basic Word/Office OMML math nodes (``m:oMath``) to readable LaTeX/text."""
    tag = _local_tag(node.tag)
    if tag == "t":
        return node.text or ""
    if tag == "f":  # fraction: num / den
        num = ""
        den = ""
        for ch in node:
            ct = _local_tag(ch.tag)
            if ct == "num":
                num = _omml_to_text(ch)
            elif ct == "den":
                den = _omml_to_text(ch)
        return f"\\frac{{{num}}}{{{den}}}"
    if tag == "sSup":
        base = sup = ""
        for ch in node:
            ct = _local_tag(ch.tag)
            if ct == "e":
                base = _omml_to_text(ch)
            elif ct == "sup":
                sup = _omml_to_text(ch)
        return f"{base}^{{{sup}}}"
    if tag == "sSub":
        base = sub = ""
        for ch in node:
            ct = _local_tag(ch.tag)
            if ct == "e":
                base = _omml_to_text(ch)
            elif ct == "sub":
                sub = _omml_to_text(ch)
        return f"{base}_{{{sub}}}"
    if tag == "rad":
        body = deg = ""
        for ch in node:
            ct = _local_tag(ch.tag)
            if ct == "e":
                body = _omml_to_text(ch)
            elif ct == "deg":
                deg = _omml_to_text(ch)
        return f"\\sqrt[{deg}]{{{body}}}" if deg.strip() else f"\\sqrt{{{body}}}"
    return "".join(_omml_to_text(ch) for ch in node)


def _docx_paragraph_to_md(p_node: Any) -> tuple[str, bool, int]:
    """Return ``(markdown_line, had_page_break, image_count)`` for a DOCX ``w:p`` element."""
    heading_level = 0
    is_list = False
    has_break = False
    image_count = 0
    for child in p_node:
        lt = _local_tag(child.tag)
        if lt == "pPr":
            for prop in child:
                pt = _local_tag(prop.tag)
                if pt == "pStyle":
                    val = next((v for k, v in prop.attrib.items() if _local_tag(k) == "val"), "")
                    m = re.match(r"^(?:Heading|عنوان)\s*([1-6])$", val.strip(), re.IGNORECASE)
                    if m:
                        heading_level = int(m.group(1))
                    elif val.strip().lower() == "title":
                        heading_level = 1
                elif pt == "numPr":
                    is_list = True
                elif pt == "pageBreakBefore":
                    has_break = True

    parts: list[str] = []
    for child in p_node:
        lt = _local_tag(child.tag)
        if lt == "oMathPara":
            expr = _omml_to_text(child).strip()
            if expr:
                parts.append(f"\n$$\n{expr}\n$$\n")
        elif lt == "oMath":
            expr = _omml_to_text(child).strip()
            if expr:
                parts.append(f"${expr}$")
        elif lt == "r":
            for sub in child:
                st = _local_tag(sub.tag)
                if st == "t" and sub.text:
                    parts.append(sub.text)
                elif st == "tab":
                    parts.append(" ")
                elif st == "br":
                    br_type = next((v for k, v in sub.attrib.items() if _local_tag(k) == "type"), "")
                    if br_type == "page":
                        has_break = True
                    else:
                        parts.append("\n")
                elif st == "lastRenderedPageBreak":
                    has_break = True
                elif st == "drawing":
                    for desc in sub.iter():
                        if _local_tag(desc.tag) == "blip":
                            image_count += 1
        elif lt == "hyperlink":
            for desc in child.iter():
                if _local_tag(desc.tag) == "t" and desc.text:
                    parts.append(desc.text)

    text = "".join(parts).strip()
    if not text:
        return "", has_break, image_count
    if heading_level > 0:
        return f"{'#' * heading_level} {text}", has_break, image_count
    if is_list and not text.startswith(("- ", "* ")):
        return f"- {text}", has_break, image_count
    return text, has_break, image_count


def parse_docx_document(raw_bytes: bytes) -> list[ParsedPage]:
    """Parse an Office Word ``.docx`` (OOXML) document into RTL-safe Markdown ``ParsedPage`` items."""
    from app.services.upload_guard import validate_zip_archive_safety

    members = validate_zip_archive_safety(raw_bytes)
    if "word/document.xml" not in members:
        raise ValueError("فایل Word (.docx) فاقد word/document.xml معتبر است.")

    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        root = _parse_xml_safe(zf.read("word/document.xml"))
        chart_members = [m for m in members if m.startswith("word/charts/") and m.endswith(".xml")]
        media_members = [m for m in members if m.startswith("word/media/")]

    body = next((el for el in root if _local_tag(el.tag) == "body"), None)
    if body is None:
        raise ValueError("بدنهٔ سند Word (.docx) یافت نشد.")

    page_blocks: list[list[str]] = [[]]
    page_visuals: list[list[dict[str, str]]] = [[]]
    img_counter = 0

    for child in body:
        lt = _local_tag(child.tag)
        if lt == "p":
            md_line, had_break, img_cnt = _docx_paragraph_to_md(child)
            if had_break and page_blocks[-1]:
                page_blocks.append([])
                page_visuals.append([])
            if img_cnt:
                for _ in range(img_cnt):
                    img_counter += 1
                    page_visuals[-1].append(
                        {
                            "label": f"تصویر {img_counter}",
                            "type": "image",
                            "scientific_description": f"تصویر تعبیه‌شده در فایل Word (شماره {img_counter})",
                        }
                    )
            if md_line:
                page_blocks[-1].append(md_line)
        elif lt == "tbl":
            rows: list[list[str]] = []
            for tr in child:
                if _local_tag(tr.tag) != "tr":
                    continue
                row_cells: list[str] = []
                for tc in tr:
                    if _local_tag(tc.tag) != "tc":
                        continue
                    cell_parts: list[str] = []
                    for p in tc:
                        if _local_tag(p.tag) == "p":
                            line, _hb, _ic = _docx_paragraph_to_md(p)
                            if line:
                                cell_parts.append(line.lstrip("#").strip())
                    row_cells.append(" ".join(cell_parts))
                rows.append(row_cells)
            tbl_md = _rows_to_markdown_table(rows)
            if tbl_md:
                page_blocks[-1].append(tbl_md)
        elif lt == "oMathPara":
            expr = _omml_to_text(child).strip()
            if expr:
                page_blocks[-1].append(f"$$\n{expr}\n$$")

    if chart_members and page_visuals:
        for i, cm in enumerate(chart_members, start=1):
            page_visuals[0].append(
                {
                    "label": f"نمودار Word {i}",
                    "type": "chart",
                    "scientific_description": f"نمودار تعبیه‌شده ({PurePosixPath(cm).name})",
                }
            )
    elif media_members and img_counter == 0 and page_visuals:
        for i, mm in enumerate(media_members[:12], start=1):
            page_visuals[0].append(
                {
                    "label": f"رسانه {i}",
                    "type": "image",
                    "scientific_description": f"تصویر تعبیه‌شده ({PurePosixPath(mm).name})",
                }
            )

    segments: list[tuple[str, list[dict[str, str]]]] = []
    for blocks, visuals in zip(page_blocks, page_visuals):
        combined = "\n\n".join(blocks).strip()
        if not combined and not visuals:
            continue
        if len(combined) > 3800:
            for c_idx, chunk in enumerate(_chunk_long_markdown(combined)):
                segments.append((chunk, visuals if c_idx == 0 else []))
        else:
            segments.append((combined or "(صفحهٔ دارای تصویر/نمودار)", visuals))

    if not segments:
        raise ValueError("هیچ محتوای متنی یا جدولی قابل‌استخراجی در فایل Word (.docx) یافت نشد.")

    carry_num: int | None = None
    carry_title: str | None = None
    pages: list[ParsedPage] = []
    for idx, (md_text, visuals) in enumerate(segments, start=1):
        chap_num, chap_title = _extract_chapter_info(
            md_text, default_number=carry_num, default_title=carry_title
        )
        carry_num, carry_title = chap_num, chap_title
        warnings: list[str] = []
        dw = _unbalanced_dollars(md_text)
        if dw:
            warnings.append(dw)
        pages.append(
            ParsedPage(
                page_index=idx,
                printed_page_number=idx,
                chapter_number=chap_num,
                chapter_title=chap_title,
                markdown_content=md_text,
                visual_elements=visuals,
                warnings=warnings,
            )
        )
    return pages


def parse_pptx_document(raw_bytes: bytes) -> list[ParsedPage]:
    """Parse an Office PowerPoint ``.pptx`` presentation (one ``ParsedPage`` per slide)."""
    from app.services.upload_guard import validate_zip_archive_safety

    members = validate_zip_archive_safety(raw_bytes)
    slide_re = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
    slides: list[tuple[int, str]] = []
    for m in members:
        match = slide_re.match(m)
        if match:
            slides.append((int(match.group(1)), m))
    slides.sort(key=lambda item: item[0])
    if not slides:
        raise ValueError("فایل PowerPoint (.pptx) فاقد اسلاید معتبر است.")

    member_set = set(members)
    chart_members = [m for m in members if m.startswith("ppt/charts/") and m.endswith(".xml")]
    pages: list[ParsedPage] = []

    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        for seq_idx, (slide_num, slide_path) in enumerate(slides, start=1):
            root = _parse_xml_safe(zf.read(slide_path))
            title_text = ""
            blocks: list[str] = []
            visuals: list[dict[str, str]] = []
            pic_count = 0

            for elem in root.iter():
                lt = _local_tag(elem.tag)
                if lt == "sp":
                    is_title = False
                    for desc in elem.iter():
                        if _local_tag(desc.tag) == "ph":
                            ph_type = desc.attrib.get("type", "").lower()
                            if ph_type in {"title", "ctrtitle"}:
                                is_title = True
                    paras: list[str] = []
                    for p in elem.iter():
                        if _local_tag(p.tag) == "p":
                            line = "".join(
                                (t.text or "") for t in p.iter() if _local_tag(t.tag) == "t"
                            ).strip()
                            if line:
                                paras.append(line)
                    if not paras:
                        continue
                    if is_title and not title_text:
                        title_text = paras[0]
                        blocks.append(f"## اسلاید {slide_num}: {title_text}")
                        for rest in paras[1:]:
                            blocks.append(f"- {rest}")
                    else:
                        for line in paras:
                            blocks.append(f"- {line}")
                elif lt == "tbl":
                    rows: list[list[str]] = []
                    for tr in elem:
                        if _local_tag(tr.tag) != "tr":
                            continue
                        row_cells: list[str] = []
                        for tc in tr:
                            if _local_tag(tc.tag) != "tc":
                                continue
                            txt = " ".join(
                                (t.text or "").strip()
                                for t in tc.iter()
                                if _local_tag(t.tag) == "t" and (t.text or "").strip()
                            )
                            row_cells.append(txt)
                        rows.append(row_cells)
                    tbl_md = _rows_to_markdown_table(rows)
                    if tbl_md:
                        blocks.append(tbl_md)
                elif lt == "pic":
                    pic_count += 1
                    visuals.append(
                        {
                            "label": f"تصویر اسلاید {slide_num} ({pic_count})",
                            "type": "image",
                            "scientific_description": f"تصویر تعبیه‌شده در اسلاید {slide_num}",
                        }
                    )
                elif lt == "chart":
                    visuals.append(
                        {
                            "label": f"نمودار اسلاید {slide_num}",
                            "type": "chart",
                            "scientific_description": f"نمودار تعبیه‌شده در اسلاید {slide_num}",
                        }
                    )

            notes_path = f"ppt/notesSlides/notesSlide{slide_num}.xml"
            if notes_path in member_set:
                notes_root = _parse_xml_safe(zf.read(notes_path))
                note_lines = [
                    (t.text or "").strip()
                    for t in notes_root.iter()
                    if _local_tag(t.tag) == "t" and (t.text or "").strip()
                ]
                note_body = " ".join(line for line in note_lines if line != str(slide_num)).strip()
                if note_body:
                    blocks.append(f"> یادداشت اسلاید: {note_body}")

            if seq_idx == 1 and chart_members and not any(v["type"] == "chart" for v in visuals):
                for ci, cm in enumerate(chart_members, start=1):
                    visuals.append(
                        {
                            "label": f"نمودار ارائه {ci}",
                            "type": "chart",
                            "scientific_description": f"نمودار تعبیه‌شده ({PurePosixPath(cm).name})",
                        }
                    )

            md_text = "\n\n".join(blocks).strip() or f"## اسلاید {slide_num}\n\n(اسلاید بدون متن)"
            pages.append(
                ParsedPage(
                    page_index=seq_idx,
                    printed_page_number=slide_num,
                    chapter_number=None,
                    chapter_title=title_text or f"اسلاید {slide_num}",
                    markdown_content=md_text,
                    visual_elements=visuals,
                    warnings=[],
                )
            )
    return pages


def _xlsx_col_index(cell_ref: str) -> int:
    match = re.match(r"^([A-Za-z]+)", cell_ref or "")
    if not match:
        return 0
    total = 0
    for ch in match.group(1).upper():
        total = total * 26 + (ord(ch) - ord("A") + 1)
    return max(0, total - 1)


def parse_xlsx_document(raw_bytes: bytes) -> list[ParsedPage]:
    """Parse an Office Excel ``.xlsx`` workbook into Markdown tables (per worksheet)."""
    from app.services.upload_guard import validate_zip_archive_safety

    members = validate_zip_archive_safety(raw_bytes)
    member_set = set(members)
    sheet_re = re.compile(r"^xl/worksheets/sheet(\d+)\.xml$")
    sheet_files: list[tuple[int, str]] = []
    for m in members:
        match = sheet_re.match(m)
        if match:
            sheet_files.append((int(match.group(1)), m))
    sheet_files.sort(key=lambda item: item[0])
    if not sheet_files:
        raise ValueError("فایل Excel (.xlsx) فاقد کاربرگ (worksheet) معتبر است.")

    chart_members = [m for m in members if m.startswith("xl/charts/") and m.endswith(".xml")]
    pages: list[ParsedPage] = []

    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in member_set:
            ss_root = _parse_xml_safe(zf.read("xl/sharedStrings.xml"))
            for si in ss_root:
                if _local_tag(si.tag) == "si":
                    shared_strings.append(
                        "".join((t.text or "") for t in si.iter() if _local_tag(t.tag) == "t")
                    )

        sheet_names: list[str] = []
        if "xl/workbook.xml" in member_set:
            wb_root = _parse_xml_safe(zf.read("xl/workbook.xml"))
            for sh in wb_root.iter():
                if _local_tag(sh.tag) == "sheet":
                    name = sh.attrib.get("name", "").strip()
                    if name:
                        sheet_names.append(name)

        for seq_idx, (sheet_num, sheet_path) in enumerate(sheet_files, start=1):
            sheet_title = (
                sheet_names[seq_idx - 1]
                if seq_idx - 1 < len(sheet_names)
                else f"کاربرگ {sheet_num}"
            )
            root = _parse_xml_safe(zf.read(sheet_path))
            rows: list[list[str]] = []
            for row_el in root.iter():
                if _local_tag(row_el.tag) != "row":
                    continue
                row_map: dict[int, str] = {}
                max_col = -1
                fallback_col = 0
                for c_el in row_el:
                    if _local_tag(c_el.tag) != "c":
                        continue
                    ref = c_el.attrib.get("r", "")
                    col_idx = _xlsx_col_index(ref) if ref else fallback_col
                    fallback_col = col_idx + 1
                    cell_type = c_el.attrib.get("t", "")
                    val = ""
                    if cell_type == "inlineStr":
                        val = "".join(
                            (t.text or "") for t in c_el.iter() if _local_tag(t.tag) == "t"
                        )
                    else:
                        v_el = next((ch for ch in c_el if _local_tag(ch.tag) == "v"), None)
                        raw_val = (v_el.text or "").strip() if v_el is not None else ""
                        if cell_type == "s" and raw_val.isdigit():
                            s_idx = int(raw_val)
                            val = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else raw_val
                        elif cell_type == "b":
                            val = "درست" if raw_val == "1" else "نادرست"
                        else:
                            val = raw_val
                    if col_idx <= 40:  # guard pathological sparse spreadsheets
                        row_map[col_idx] = val
                        max_col = max(max_col, col_idx)
                if max_col >= 0:
                    line = [row_map.get(i, "") for i in range(max_col + 1)]
                    if any(cell.strip() for cell in line):
                        rows.append(line)
                if len(rows) >= 2000:
                    break

            tbl_md = _rows_to_markdown_table(rows)
            if not tbl_md:
                continue
            visuals: list[dict[str, str]] = []
            if seq_idx == 1 and chart_members:
                for ci, cm in enumerate(chart_members, start=1):
                    visuals.append(
                        {
                            "label": f"نمودار اکسل {ci}",
                            "type": "chart",
                            "scientific_description": f"نمودار تعبیه‌شده ({PurePosixPath(cm).name})",
                        }
                    )
            md_text = f"## {sheet_title}\n\n{tbl_md}"
            pages.append(
                ParsedPage(
                    page_index=len(pages) + 1,
                    printed_page_number=len(pages) + 1,
                    chapter_number=seq_idx,
                    chapter_title=sheet_title,
                    markdown_content=md_text,
                    visual_elements=visuals,
                    warnings=[],
                )
            )

    if not pages:
        raise ValueError("هیچ دادهٔ جدولی قابل‌استخراجی در فایل Excel (.xlsx) یافت نشد.")
    return pages


_ZIP_INNER_FORMATS: dict[str, Literal["markdown", "json", "html", "docx", "pptx", "xlsx"]] = {
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "markdown",
    ".json": "json",
    ".html": "html",
    ".htm": "html",
    ".docx": "docx",
    ".pptx": "pptx",
    ".xlsx": "xlsx",
}


def parse_zip_bundle_document(raw_bytes: bytes) -> list[ParsedPage]:
    """Parse a ZIP archive batch of supported documents with strict zip-bomb protection."""
    from app.services.upload_guard import validate_zip_archive_safety

    safe_members = validate_zip_archive_safety(raw_bytes, forbid_nested_zip=True)
    candidates = sorted(
        m
        for m in safe_members
        if not PurePosixPath(m).name.startswith(".")
        and "__MACOSX" not in PurePosixPath(m).parts
        and PurePosixPath(m).suffix.lower() in _ZIP_INNER_FORMATS
    )
    if not candidates:
        raise ValueError(
            "هیچ فایل پشتیبانی‌شده‌ای (.md, .txt, .json, .html, .docx, .pptx, .xlsx) در بستهٔ ZIP یافت نشد."
        )

    combined: list[ParsedPage] = []
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        for member in candidates:
            suffix = PurePosixPath(member).suffix.lower()
            inner_fmt = _ZIP_INNER_FORMATS[suffix]
            inner_bytes = zf.read(member)
            if not inner_bytes.strip():
                continue
            sub_pages = parse_structured_document(inner_bytes, fmt=inner_fmt)
            stem = PurePosixPath(member).stem
            for sp in sub_pages:
                combined.append(
                    ParsedPage(
                        page_index=len(combined) + 1,
                        printed_page_number=sp.printed_page_number or (len(combined) + 1),
                        chapter_number=sp.chapter_number,
                        chapter_title=sp.chapter_title or stem,
                        markdown_content=sp.markdown_content,
                        visual_elements=list(sp.visual_elements),
                        warnings=list(sp.warnings),
                    )
                )

    if not combined:
        raise ValueError("فایل‌های درون بستهٔ ZIP فاقد محتوای متنی قابل‌استخراج بودند.")
    return combined


def parse_structured_document(
    raw_bytes: bytes,
    *,
    fmt: Literal["markdown", "json", "html", "docx", "pptx", "xlsx", "zip"],
) -> list[ParsedPage]:
    """Dispatch structured document parsing for all non-PDF upload formats."""
    if fmt == "markdown":
        return parse_markdown_document(raw_bytes)
    if fmt == "json":
        return parse_json_document(raw_bytes)
    if fmt == "html":
        return parse_html_document(raw_bytes)
    if fmt == "docx":
        return parse_docx_document(raw_bytes)
    if fmt == "pptx":
        return parse_pptx_document(raw_bytes)
    if fmt == "xlsx":
        return parse_xlsx_document(raw_bytes)
    if fmt == "zip":
        return parse_zip_bundle_document(raw_bytes)
    raise ValueError(f"unsupported structured format: {fmt}")
