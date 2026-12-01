"""Owner-only, read-only retrieval over the review-gated Physics 3 package."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.services.local_bge_embeddings import embed_texts

PACKAGE_DIR = (
    Path(__file__).resolve().parents[2]
    / "storage"
    / "rag_imports"
    / "Darsyar_Physics3_ReadyForReview"
)
EXPECTED_MODEL = "BAAI/bge-m3"
EXPECTED_DIMENSION = 1024
MAX_CONTEXT_CHARS = 4200


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@lru_cache(maxsize=1)
def _load_staged_pages() -> tuple[dict[str, Any], ...]:
    manifest_path = PACKAGE_DIR / "embeddings" / "bge_m3_local_embedding_manifest.json"
    vectors_path = PACKAGE_DIR / "embeddings" / "bge_m3_pages_dense.jsonl"
    pages_path = PACKAGE_DIR / "extracted" / "pages.jsonl"
    if not all(path.is_file() for path in (manifest_path, vectors_path, pages_path)):
        raise RuntimeError("Physics 3 staging package is incomplete")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_hash = manifest.get("page_vectors", {}).get("output_sha256")
    if (
        manifest.get("status") != "generated_local_review_gated"
        or manifest.get("model_id") != EXPECTED_MODEL
        or manifest.get("embedding_dimension") != EXPECTED_DIMENSION
        or manifest.get("review_status") != "needs_review"
        or not expected_hash
        or _sha256(vectors_path) != expected_hash
    ):
        raise RuntimeError("Physics 3 staging package failed its model, review, or hash guard")

    page_rows: dict[int, dict[str, Any]] = {}
    with pages_path.open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            item = json.loads(line)
            index = item.get("pdf_page")
            status = str(item.get("review_status") or "").casefold()
            text = item.get("text_normalized") or item.get("text_raw")
            if (
                isinstance(index, int)
                and not isinstance(index, bool)
                and status in {"needs_visual_qa", "needs_review", "pending"}
                and isinstance(text, str)
                and text.strip()
            ):
                page_rows[index] = item

    records: list[dict[str, Any]] = []
    with vectors_path.open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            item = json.loads(line)
            index = item.get("pdf_page_index")
            page = page_rows.get(index) if isinstance(index, int) else None
            vector = item.get("embedding")
            if (
                page is None
                or item.get("embedding_model") != EXPECTED_MODEL
                or item.get("embedding_revision") != manifest.get("model_revision")
                or item.get("embedding_dimension") != EXPECTED_DIMENSION
                or item.get("embedding_normalized") is not True
                or item.get("review_status") != "needs_review"
                or not isinstance(vector, list)
                or len(vector) != EXPECTED_DIMENSION
            ):
                raise RuntimeError("Physics 3 staging vector metadata or review state is invalid")
            records.append(
                {
                    "id": str(item.get("id") or ""),
                    "pdf_page_index": index,
                    "printed_page_number": item.get("printed_page_number"),
                    "chapter_number": item.get("chapter_number"),
                    "chapter_title": item.get("chapter_title"),
                    "text": str(page.get("text_normalized") or page.get("text_raw") or ""),
                    "vector": [float(value) for value in vector],
                    "review_status": "needs_review",
                }
            )
    if len(records) != int(manifest.get("page_vectors", {}).get("count") or 0):
        raise RuntimeError("Physics 3 staging package page count does not match its manifest")
    return tuple(records)


async def search_physics3_staging(query: str, *, top_k: int = 3) -> list[dict[str, Any]]:
    """Search only the locally staged page vectors; never import or activate the book."""
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("query must not be empty")
    if not 1 <= top_k <= 5:
        raise ValueError("top_k must be between 1 and 5")
    records = _load_staged_pages()
    settings = get_settings()
    query_vector = (
        await embed_texts(
            [cleaned],
            model_path=getattr(settings, "local_embedding_model_path", None),
            python_path=getattr(settings, "local_embedding_python", None),
            expected_dimension=EXPECTED_DIMENSION,
        )
    )[0]
    if len(query_vector) != EXPECTED_DIMENSION:
        raise RuntimeError("Local BGE-M3 query vector has an incompatible dimension")

    ranked = sorted(
        (
            (sum(a * b for a, b in zip(query_vector, page["vector"], strict=True)), page)
            for page in records
        ),
        key=lambda pair: pair[0],
        reverse=True,
    )[:top_k]
    results: list[dict[str, Any]] = []
    remaining = MAX_CONTEXT_CHARS
    for score, page in ranked:
        if remaining <= 0:
            break
        excerpt = page["text"][: min(1600, remaining)].strip()
        remaining -= len(excerpt)
        results.append(
            {
                "document_id": "C112209-physics3-1405",
                "book_title": "فیزیک ۳ — بستهٔ staging بازبینی‌نشده",
                "pdf_page_index": page["pdf_page_index"],
                "printed_page_number": page["printed_page_number"],
                "chapter_number": page["chapter_number"],
                "chapter_title": page["chapter_title"],
                "review_status": page["review_status"],
                "score": float(score),
                "excerpt": excerpt,
            }
        )
    return results
