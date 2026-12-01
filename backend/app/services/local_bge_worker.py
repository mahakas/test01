"""Offline line-oriented worker for BGE-M3, isolated from the web process dependencies."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import traceback


def _send(payload: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def main() -> int:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    model_path = (sys.argv[1] if len(sys.argv) > 1 else "BAAI/bge-m3").strip()
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(
                model_path,
                device="cpu",
                local_files_only=True,
                trust_remote_code=True,
            )
            dimension = int(model.get_sentence_embedding_dimension())
    except Exception as error:  # noqa: BLE001 - report only a safe category to the parent
        _send({"ready": False, "error_type": type(error).__name__})
        return 2

    _send({"ready": True, "dimension": dimension})
    for raw in sys.stdin:
        try:
            request = json.loads(raw)
            texts = request.get("texts") if isinstance(request, dict) else None
            if not isinstance(texts, list) or not texts or not all(isinstance(item, str) for item in texts):
                _send({"ok": False, "error": "invalid_request"})
                continue
            with contextlib.redirect_stdout(sys.stderr):
                vectors = model.encode(
                    texts,
                    normalize_embeddings=True,
                    convert_to_numpy=True,
                    show_progress_bar=False,
                    batch_size=min(16, len(texts)),
                )
            _send({"ok": True, "vectors": vectors.tolist()})
        except Exception as error:  # noqa: BLE001 - never echo source text or request data
            _send({"ok": False, "error": "inference_failed", "error_type": type(error).__name__})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
