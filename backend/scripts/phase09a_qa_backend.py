"""Phase 09-A: QA backend launcher with a DETERMINISTIC fake LLM gateway.

Browser-QA plumbing only: the fake lets the real tutor/retrieval/citation code
paths execute end to end in the browser. It makes NO model-quality claim — the
report records that explicitly. Retrieval, citation validation and grounding
run against the REAL PostgreSQL QA database exactly as in production.

Run:
    cd backend && .venv/bin/python scripts/phase09a_qa_backend.py [port]
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

PG_HOST = "/home/z/my-project/scripts/phase09a/pgdata"
PG_PORT = 5433
PG_DB = "darsyar_qa09a"
EMBED_MODEL = "qa09a-deterministic-v1"

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
os.environ["DATABASE_URL"] = f"postgresql+asyncpg://postgres@/{PG_DB}?host={PG_HOST}&port={PG_PORT}"
os.environ["DEMO_MODE"] = "false"
os.environ["VECTOR_BACKEND"] = "pgvector"
os.environ["EMBEDDING_MODEL"] = EMBED_MODEL
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["APP_ENV"] = "local"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import math


def _fnv1a(data: bytes) -> int:
    h = 0x811C9DC5
    for byte in data:
        h ^= byte
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def deterministic_embed(texts):
    out = []
    for value in texts:
        normalized = value.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ").casefold()
        vec = [0.0] * 256
        for i in range(max(0, len(normalized) - 2)):
            vec[_fnv1a(normalized[i : i + 3].encode()) % 256] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        out.append([v / norm for v in vec])
    return out


async def fake_embed_via_gateway(*, ctx, texts, session=None, **kwargs):  # noqa: ANN001, ANN003
    return SimpleNamespace(content=deterministic_embed(list(texts)), model_name=EMBED_MODEL)


# The scripted reply is switched at QA runtime through /tmp/qa09a_reply.txt.
DEFAULT_REPLY = "سرعت نور در خلأ حدود ۳۰۰ هزار کیلومتر بر ثانیه است (صفحهٔ ۳۰)."
REPLIES: dict = {"calls": 0}


def _next_reply() -> str:
    path = Path("/tmp/qa09a_reply.txt")
    try:
        return path.read_text(encoding="utf-8").strip() or DEFAULT_REPLY
    except OSError:
        return DEFAULT_REPLY


async def fake_complete_text(model, messages):  # noqa: ANN001
    REPLIES["calls"] += 1
    return _next_reply()


async def fake_stream_text(model, messages, on_chunk):  # noqa: ANN001
    REPLIES["calls"] += 1
    content = _next_reply()
    for start in range(0, len(content), 24):
        await on_chunk(content[start : start + 24])
        await asyncio.sleep(0.05)
    return content


async def fake_complete_json(model, messages):  # noqa: ANN001
    REPLIES["calls"] += 1
    return {"facts": []}


async def _noop_audit(**kwargs):  # noqa: ANN002, ANN003
    return None


def patch() -> None:
    from app.services import ai_gateway, retrieval_service

    retrieval_service.embed_via_gateway = fake_embed_via_gateway
    ai_gateway.complete_text = fake_complete_text
    ai_gateway.stream_text = fake_stream_text
    ai_gateway.complete_json = fake_complete_json
    ai_gateway.record_decision_audit = _noop_audit


async def main() -> int:
    patch()
    import uvicorn

    config = uvicorn.Config("app.main:app", host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    await server.serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
