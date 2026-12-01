from types import SimpleNamespace

import pytest

from app.services import ai_gateway, retrieval_service, staging_rag_service

# The Physics 3 review package is owner-only material: it lives under
# backend/storage/, which is git-ignored, so a clean checkout (CI, a new
# Codespace, a fresh clone) never has it. Those tests exercise the package
# itself, so they are skipped when it is absent instead of failing the suite;
# the staging endpoints keep failing closed at runtime either way.
_STAGING_PACKAGE_PRESENT = (
    (staging_rag_service.PACKAGE_DIR / "embeddings" / "bge_m3_pages_dense.jsonl").is_file()
    and (staging_rag_service.PACKAGE_DIR / "extracted" / "pages.jsonl").is_file()
)
requires_staging_package = pytest.mark.skipif(
    not _STAGING_PACKAGE_PRESENT,
    reason="owner-only Physics 3 staging package is not present (backend/storage is git-ignored)",
)


@pytest.mark.asyncio
async def test_local_embedding_backend_uses_only_local_bge(monkeypatch):
    settings = SimpleNamespace(
        embedding_backend="local_bge_m3",
        embedding_model="BAAI/bge-m3",
        embedding_dimension=1024,
        local_embedding_model_path=None,
        local_embedding_python=None,
    )
    monkeypatch.setattr(ai_gateway, "get_settings", lambda: settings)
    observed = {}

    async def local_embed(texts, **kwargs):
        observed["texts"] = texts
        observed["kwargs"] = kwargs
        return [[0.0] * 1024 for _ in texts]

    async def forbidden_provider_call(*_args, **_kwargs):
        pytest.fail("provider fallback must not be used for local BGE embeddings")

    async def fake_audit(**_kwargs):
        return "mock-audit-id"

    monkeypatch.setattr(ai_gateway, "embed_local_texts", local_embed)
    monkeypatch.setattr(ai_gateway, "_call_provider_candidates", forbidden_provider_call)
    monkeypatch.setattr(ai_gateway, "_write_audit", fake_audit)

    result = await ai_gateway.embed_via_gateway(
        ctx=ai_gateway.CallContext(feature_key="test", user_id="test-user"),
        texts=["synthetic test query"],
    )

    assert observed["texts"] == ["synthetic test query"]
    assert observed["kwargs"]["expected_dimension"] == 1024
    assert len(result.content) == 1 and len(result.content[0]) == 1024
    assert result.audit_id == "mock-audit-id"


@pytest.mark.asyncio
async def test_local_embedding_dimension_mismatch_is_rejected(monkeypatch):
    settings = SimpleNamespace(
        embedding_backend="local_bge_m3",
        embedding_model="BAAI/bge-m3",
        embedding_dimension=1024,
        local_embedding_model_path=None,
        local_embedding_python=None,
    )
    monkeypatch.setattr(ai_gateway, "get_settings", lambda: settings)

    async def wrong_dimension(_texts, **_kwargs):
        return [[0.0] * 1536]

    monkeypatch.setattr(ai_gateway, "embed_local_texts", wrong_dimension)
    with pytest.raises(RuntimeError, match="dimension"):
        await ai_gateway.embed_via_gateway(
            ctx=ai_gateway.CallContext(feature_key="test", user_id="test-user"),
            texts=["synthetic test query"],
        )


def test_pgvector_table_is_separated_by_embedding_backend(monkeypatch):
    monkeypatch.setattr(
        retrieval_service,
        "get_settings",
        lambda: SimpleNamespace(embedding_backend="local_bge_m3"),
    )
    assert retrieval_service._pgvector_table_name() == "book_page_embeddings_bge_m3"

    monkeypatch.setattr(
        retrieval_service,
        "get_settings",
        lambda: SimpleNamespace(embedding_backend="provider"),
    )
    assert retrieval_service._pgvector_table_name() == "book_page_embeddings"


@pytest.mark.asyncio
async def test_existing_qdrant_collection_dimension_mismatch_fails_closed(monkeypatch):
    class FakeQdrant:
        created = False

        async def collection_exists(self, _name):
            return True

        async def get_collection(self, _name):
            return SimpleNamespace(
                config=SimpleNamespace(
                    params=SimpleNamespace(vectors=SimpleNamespace(size=1536))
                )
            )

        async def create_collection(self, *_args, **_kwargs):
            self.created = True

    client = FakeQdrant()
    settings = SimpleNamespace(
        vector_backend="qdrant",
        qdrant_collection="test-bge-collection",
        embedding_backend="local_bge_m3",
        embedding_dimension=1024,
    )
    monkeypatch.setattr(retrieval_service, "get_settings", lambda: settings)
    monkeypatch.setattr(retrieval_service, "_get_qdrant", lambda: client)

    with pytest.raises(RuntimeError, match="dimension"):
        await retrieval_service.ensure_collection()
    assert client.created is False


@requires_staging_package
def test_staged_physics3_vectors_are_review_gated_and_1024_dimensional():
    records = staging_rag_service._load_staged_pages()
    assert len(records) == 171
    assert all(row["review_status"] == "needs_review" for row in records)
    assert all(len(row["vector"]) == 1024 for row in records)


@requires_staging_package
@pytest.mark.asyncio
async def test_staging_search_uses_local_query_embedding_and_returns_review_status(monkeypatch):
    records = staging_rag_service._load_staged_pages()
    expected_id = records[0]["pdf_page_index"]
    observed = {}

    async def local_embed(texts, **kwargs):
        observed["texts"] = texts
        observed["kwargs"] = kwargs
        return [records[0]["vector"]]

    monkeypatch.setattr(staging_rag_service, "embed_texts", local_embed)
    monkeypatch.setattr(
        staging_rag_service,
        "get_settings",
        lambda: SimpleNamespace(
            local_embedding_model_path="/mock/model",
            local_embedding_python="/mock/python",
        ),
    )

    results = await staging_rag_service.search_physics3_staging(
        "synthetic staging query", top_k=1
    )
    assert observed["texts"] == ["synthetic staging query"]
    assert observed["kwargs"]["model_path"] == "/mock/model"
    assert observed["kwargs"]["python_path"] == "/mock/python"
    assert observed["kwargs"]["expected_dimension"] == 1024
    assert results[0]["pdf_page_index"] == expected_id
    assert results[0]["review_status"] == "needs_review"
