"""Locust load-test scenarios for Darsyar (Phase 14 — T14.2).

Covers the roadmap trio:

* ``SSEChatFlow``        — concurrent tutor SSE streams (start + consume).
* ``RagRetrievalFlow``   — RAG-grounded tutor ask + retrieval-heavy reads.
* ``IngestPodcastQueue`` — podcast/ingest queue enqueue + status polling.
* ``ReadOnlyBaseline``   — the «normal APIs» whose p95 must stay < 300ms
  (health, catalog, admin overview) — the acceptance metric.

Run (against any deployment; env-configured credentials)::

    export LOADTEST_PHONE=09120000002 LOADTEST_PASSWORD=LoadTestPass1
    export LOADTEST_ADMIN_PASSWORD=AdminPassForLoad1     # optional admin flows
    locust -f backend/loadtests/locustfile.py --host http://127.0.0.1:8090 \\
        --headless -u 20 -r 5 -t 60s --csv /tmp/darsyar_load

Real measured numbers (sandbox run) live in ``docs/LOAD_TESTING.md``.
"""

from __future__ import annotations

import itertools
import json
import os
import random
import time

from locust import HttpUser, between, events, tag, task

ADMIN_USERNAME = os.getenv("LOADTEST_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("LOADTEST_ADMIN_PASSWORD", "")
PHONE = os.getenv("LOADTEST_PHONE", "09120000002")
PHONE_POOL_PREFIX = os.getenv("LOADTEST_PHONE_POOL_PREFIX", "")  # e.g. 09120000 (pool of 20)
PASSWORD = os.getenv("LOADTEST_PASSWORD", "LoadTestPass1")
TOKEN = os.getenv("LOADTEST_TOKEN", "")

_phone_counter = itertools.count(10)


class DarsyarUser(HttpUser):
    wait_time = between(0.4, 1.2)
    token: str = ""
    admin_token: str = ""
    book_id: int | None = None

    def on_start(self) -> None:
        phone = PHONE
        if PHONE_POOL_PREFIX:
            # One account per virtual user: keeps per-phone login limits and
            # per-user AI quotas from masking throughput (see docs/LOAD_TESTING.md).
            phone = f"{PHONE_POOL_PREFIX}{next(_phone_counter):03d}"
        if TOKEN:
            self.token = TOKEN
        else:
            with self.client.post(
                "/api/v1/auth/login",
                json={"phone_number": phone, "password": PASSWORD},
                name="/api/v1/auth/login [setup]",
                catch_response=True,
            ) as res:
                if res.status_code != 200:
                    res.failure(f"login failed: {res.status_code}")
                    return
                payload = res.json()
                self.token = payload.get("token") or payload.get("access_token") or ""
        if ADMIN_PASSWORD:
            with self.client.post(
                "/api/v1/admin/auth/login",
                json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
                name="/api/v1/admin/auth/login [setup]",
                catch_response=True,
            ) as res:
                if res.status_code == 200:
                    self.admin_token = res.json().get("token", "")

    # ------------------------------------------------------------------ baseline

    @tag("baseline")
    @task(4)
    def health_and_catalog_reads(self) -> None:
        self.client.get("/health", name="/health")
        self.client.get(
            "/api/v1/curriculum/catalog-textbooks?grade_number=6",
            name="/api/v1/curriculum/catalog-textbooks",
        )

    @tag("baseline")
    @task(2)
    def admin_overview(self) -> None:
        if not self.admin_token:
            return
        self.client.get(
            "/api/v1/admin/overview",
            headers={"X-Admin-Token": self.admin_token},
            name="/api/v1/admin/overview",
        )

    # ------------------------------------------------------------------ SSE

    @tag("sse")
    @task(2)
    def concurrent_sse_stream(self) -> None:
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        started = time.perf_counter()
        with self.client.post(
            "/api/v1/tutor/stream",
            json={"query": "خلاصهٔ این فصل را بگو", "grade_number": 6, "book_id": 1},
            headers=headers,
            name="/api/v1/tutor/stream [start]",
            catch_response=True,
        ) as res:
            if res.status_code != 200:
                res.failure(f"stream start: {res.status_code}")
                return
            stream_id = res.json().get("stream_id", "")
        if not stream_id:
            return
        with self.client.get(
            f"/api/v1/tutor/stream/{stream_id}",
            headers=headers,
            name="/api/v1/tutor/stream/{id} [sse]",
            stream=True,
            timeout=30,
            catch_response=True,
        ) as res:
            if res.status_code != 200:
                res.failure(f"sse: {res.status_code}")
                return
            first_byte = None
            chunks = 0
            for chunk in res.iter_content(chunk_size=1024):
                if first_byte is None:
                    first_byte = time.perf_counter()
                chunks += 1
            res.success()
            if first_byte is not None:
                events.request.fire(
                    request_type="SSE",
                    name="sse_time_to_first_byte",
                    response_time=(first_byte - started) * 1000,
                    response_length=chunks,
                    exception=None,
                )

    # ------------------------------------------------------------------ RAG

    @tag("rag")
    @task(3)
    def rag_retrieval_reads(self) -> None:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        self.client.get(
            "/api/v1/curriculum/catalog-textbooks?grade_number=6",
            headers=headers,
            name="/api/v1/curriculum/catalog-textbooks?grade_number=6 [rag]",
        )
        self.client.get("/api/v1/mistakes", headers=headers, name="/api/v1/mistakes [rag]")
        self.client.get("/api/v1/notebooks", headers=headers, name="/api/v1/notebooks [rag]")

    @tag("rag")
    @task(1)
    def rag_grounded_ask(self) -> None:
        if not self.token:
            return
        self.client.post(
            "/api/v1/tutor/ask",
            json={"query": "این مطلب را از روی کتاب توضیح بده", "grade_number": 6, "book_id": 1},
            headers={"Authorization": f"Bearer {self.token}"},
            name="/api/v1/tutor/ask [rag]",
            timeout=60,
        )

    # ------------------------------------------------------------------ queue

    @tag("queue")
    @task(1)
    def podcast_queue_cycle(self) -> None:
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        with self.client.post(
            "/api/v1/podcasts",
            json={"book_id": 1, "format": "brief", "chapter_numbers": [1]},
            headers=headers,
            name="/api/v1/podcasts [enqueue]",
            catch_response=True,
        ) as res:
            if res.status_code not in (200, 201, 202):
                res.failure(f"enqueue: {res.status_code}")
                return
            episode_id = res.json().get("id") or res.json().get("episode_id")
        if episode_id is None:
            return
        for _ in range(3):
            self.client.get(
                f"/api/v1/podcasts/{episode_id}/status",
                headers=headers,
                name="/api/v1/podcasts/{id}/status [queue]",
            )
            time.sleep(0.5)


@events.test_stop.add_listener
def _print_summary(environment, **_kwargs) -> None:  # type: ignore[no-untyped-def]
    stats = environment.stats.total
    print(
        json.dumps(
            {
                "requests": stats.num_requests,
                "failures": stats.num_failures,
                "p50_ms": stats.get_response_time_percentile(0.50),
                "p95_ms": stats.get_response_time_percentile(0.95),
                "p99_ms": stats.get_response_time_percentile(0.99),
                "rps": round(stats.total_rps or 0.0, 2),
            },
            ensure_ascii=False,
        )
    )
