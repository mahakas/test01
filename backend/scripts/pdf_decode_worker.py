"""Isolated PDF decode child worker (Phase 5 — T5.1).

Spawned by ``app.services.pdf_isolated`` with ``python -I`` and a stripped
environment containing ZERO database URLs, provider keys, or auth secrets.
Applies OS resource limits (``RLIMIT_CPU`` and ``RLIMIT_AS`` on POSIX) before
opening untrusted PDF bytes with PyMuPDF so a malformed/hostile PDF can never
crash or OOM the API server process.

Protocol: prints a single JSON object to stdout and exits 0 on success.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


def _apply_rlimits(max_memory_mb: int, max_cpu_seconds: int) -> None:
    try:
        import resource
    except ImportError:
        return
    if max_cpu_seconds > 0:
        try:
            soft, hard = resource.getrlimit(resource.RLIMIT_CPU)
            target = max_cpu_seconds if hard == resource.RLIM_INFINITY else min(max_cpu_seconds, hard)
            resource.setrlimit(resource.RLIMIT_CPU, (target, target))
        except (OSError, ValueError):
            pass
    if max_memory_mb > 0:
        limit_bytes = int(max_memory_mb) * 1024 * 1024
        try:
            _soft, hard = resource.getrlimit(resource.RLIMIT_AS)
            target = limit_bytes if hard == resource.RLIM_INFINITY else min(limit_bytes, hard)
            resource.setrlimit(resource.RLIMIT_AS, (target, target))
        except (OSError, ValueError):
            pass


def _norm_bbox(rect: tuple[float, float, float, float], width: float, height: float) -> dict[str, float]:
    x0, y0, x1, y1 = rect
    w = max(width, 1.0)
    h = max(height, 1.0)
    nx0 = max(0.0, min(1.0, x0 / w))
    ny0 = max(0.0, min(1.0, y0 / h))
    nx1 = max(nx0, min(1.0, x1 / w))
    ny1 = max(ny0, min(1.0, y1 / h))
    return {
        "x": round(nx0, 4),
        "y": round(ny0, 4),
        "w": round(nx1 - nx0, 4),
        "h": round(ny1 - ny0, 4),
        "page_width_pt": round(width, 2),
        "page_height_pt": round(height, 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated PDF worker")
    parser.add_argument("--op", required=True, choices=["count", "render", "bboxes"])
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=1)
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--max-memory-mb", type=int, default=1024)
    parser.add_argument("--max-cpu-seconds", type=int, default=25)
    args = parser.parse_args(argv)

    _apply_rlimits(args.max_memory_mb, args.max_cpu_seconds)

    try:
        import pymupdf
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "code": "decoder_missing", "error": str(exc)}))
        return 2

    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        print(json.dumps({"ok": False, "code": "not_found", "error": "PDF file not found"}))
        return 3

    try:
        doc = pymupdf.open(pdf_path)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "code": "invalid_pdf", "error": str(exc)[:300]}))
        return 4

    try:
        if args.op == "count":
            print(json.dumps({"ok": True, "page_count": int(doc.page_count)}))
            return 0

        if args.op == "render":
            if args.start < 1 or args.end < args.start:
                print(json.dumps({"ok": False, "code": "invalid_range", "error": "invalid page range"}))
                return 5
            if args.end > doc.page_count:
                print(
                    json.dumps(
                        {
                            "ok": False,
                            "code": "range_out_of_bounds",
                            "error": f"page range ends at {args.end}, but the PDF contains only {doc.page_count} pages",
                            "page_count": int(doc.page_count),
                        }
                    )
                )
                return 6
            out_dir = Path(args.out_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            rendered: dict[str, dict[str, Any]] = {}
            for idx in range(args.start, args.end + 1):
                page = doc[idx - 1]
                pix = page.get_pixmap(dpi=args.dpi)
                target = out_dir / f"page_{idx:04d}.png"
                pix.save(target)
                rendered[str(idx)] = {
                    "path": str(target),
                    "width_px": int(pix.width),
                    "height_px": int(pix.height),
                    "width_pt": round(float(page.rect.width), 2),
                    "height_pt": round(float(page.rect.height), 2),
                }
            print(json.dumps({"ok": True, "page_count": int(doc.page_count), "rendered": rendered}))
            return 0

        if args.op == "bboxes":
            if args.page < 1 or args.page > doc.page_count:
                print(json.dumps({"ok": False, "code": "range_out_of_bounds", "error": "page out of range"}))
                return 6
            page = doc[args.page - 1]
            pw = float(page.rect.width)
            ph = float(page.rect.height)
            blocks_out: list[dict[str, Any]] = []
            images_out: list[dict[str, Any]] = []
            for block in page.get_text("blocks"):
                x0, y0, x1, y1, text, _bno, btype = block[:7]
                norm = _norm_bbox((float(x0), float(y0), float(x1), float(y1)), pw, ph)
                if btype == 1:
                    images_out.append({"bbox": norm, "kind": "image"})
                else:
                    snippet = str(text or "").strip()
                    if snippet:
                        blocks_out.append({"bbox": norm, "text": snippet[:240]})
            # Include vector drawing clusters / embedded image rects when absent from text blocks
            try:
                for info in page.get_image_info(xrefs=False):
                    bbox = info.get("bbox")
                    if bbox and len(bbox) == 4:
                        norm = _norm_bbox(tuple(float(v) for v in bbox), pw, ph)
                        if norm["w"] > 0.03 and norm["h"] > 0.03:
                            images_out.append({"bbox": norm, "kind": "image"})
            except Exception:  # noqa: BLE001
                pass
            print(
                json.dumps(
                    {
                        "ok": True,
                        "page": args.page,
                        "width_pt": round(pw, 2),
                        "height_pt": round(ph, 2),
                        "text_blocks": blocks_out[:200],
                        "image_blocks": images_out[:60],
                    },
                    ensure_ascii=False,
                )
            )
            return 0
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "code": "decode_error", "error": str(exc)[:300]}))
        return 7
    finally:
        doc.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
