# Load-testing assets (Phase 14 — T14.2)

`locustfile.py` — Locust scenarios for concurrent SSE, RAG retrieval and the
ingest/podcast queue, plus the read-only baseline used for the p95 < 300ms
acceptance metric. Full instructions, thresholds and the real sandbox results
live in [`docs/LOAD_TESTING.md`](../../docs/LOAD_TESTING.md).

```bash
pip install locust            # dev-only; not part of requirements locks
export LOADTEST_PHONE=... LOADTEST_PASSWORD=... LOADTEST_ADMIN_PASSWORD=...
locust -f locustfile.py --host http://127.0.0.1:8090 --headless -u 20 -r 5 -t 60s --csv /tmp/darsyar_load
```
