"""Synthetic decode child for the PDFium supervisor spike (Phase 07).

NOT a real PDF processor: it reads a small synthetic fixture file and emits
progress chunks, then exits per ``--mode``:

* ``success`` — finish the decode loop, exit 0
* ``crash``   — exit 3 mid-way (simulated child failure)
* ``hang``    — loop forever until the supervisor terminates it

The child is started with ``python -I`` and a minimal env by the parent; it
must never see DB URLs or provider secrets (asserted by the parent's tests).
"""

from __future__ import annotations

import argparse
import json
import time


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["success", "crash", "hang"], default="success")
    parser.add_argument("--fixture", required=True)
    args = parser.parse_args()

    fixture = open(args.fixture, "rb").read()  # noqa: SIM115 - tiny synthetic file
    chunks = max(1, len(fixture) // 256)
    for index in range(chunks):
        # Synthetic "decode" work: one progress line per 256-byte chunk.
        print(json.dumps({"chunk": index, "bytes": len(fixture)}), flush=True)
        time.sleep(0.02)
        if args.mode == "crash" and index == max(1, chunks // 2):
            print("synthetic decoder failure", flush=True)
            return 3
        if args.mode == "hang":
            while True:  # supervisor must terminate this
                time.sleep(1)
    print("decode complete", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
