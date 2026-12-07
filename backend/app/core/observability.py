"""In-process metrics registry, Prometheus exposition & request-latency middleware.

Phase 14 — T14.4: zero-dependency observability for the operations runbook.
Route latency is recorded against the *route template* (never the raw path) so
cardinality stays bounded; percentiles use nearest-rank over a capped reservoir.

``GET /metrics`` renders the Prometheus text format and is guarded by
``METRICS_TOKEN`` (``X-Metrics-Token`` header).  Without a configured token the
endpoint is available outside production for local scraping and returns 404 in
production (``production_guard`` warns at startup until a token is set).
"""

from __future__ import annotations

import hmac
import math
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any

from fastapi import Request

_RESERVOIR = 2048


class MetricsRegistry:
    """Small, thread-unsafe-by-design registry (uvicorn event loop is single-threaded)."""

    def __init__(self) -> None:
        self.started_at = datetime.now(timezone.utc)
        self.counters: dict[str, int] = defaultdict(int)
        self.durations: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=_RESERVOIR))

    def reset(self) -> None:
        """Testing hook: wipe all series (used by test islands)."""
        self.counters.clear()
        self.durations.clear()
        self.started_at = datetime.now(timezone.utc)

    def inc(self, name: str, amount: int = 1) -> None:
        self.counters[name] += amount

    def observe_request(self, *, method: str, route: str, status: int, seconds: float) -> None:
        key = f"{method}|{route}|{status}"
        self.counters[f"http_requests_total|{key}"] += 1
        self.durations[f"{method}|{route}"].append(seconds)
        if status >= 500:
            self.inc("http_server_errors_total")
        elif status >= 400:
            self.inc("http_client_errors_total")

    def snapshot(self) -> dict[str, Any]:
        routes: dict[str, Any] = {}
        by_route: dict[tuple[str, str], dict[str, Any]] = {}
        for key, count in self.counters.items():
            if not key.startswith("http_requests_total|"):
                continue
            _, method, route, status = key.split("|", 3)
            entry = by_route.setdefault((method, route), {"count": 0, "errors_4xx": 0, "errors_5xx": 0})
            entry["count"] += count
            if status.startswith("5"):
                entry["errors_5xx"] += count
            elif status.startswith("4"):
                entry["errors_4xx"] += count
        for (method, route), entry in by_route.items():
            samples = sorted(self.durations.get(f"{method}|{route}", ()))
            entry["p50_ms"] = _percentile_ms(samples, 0.50)
            entry["p95_ms"] = _percentile_ms(samples, 0.95)
            entry["p99_ms"] = _percentile_ms(samples, 0.99)
            entry["avg_ms"] = round(sum(samples) * 1000.0 / len(samples), 2) if samples else 0.0
            routes[f"{method} {route}"] = entry
        total = sum(e["count"] for e in routes.values())
        errors_5xx = sum(e["errors_5xx"] for e in routes.values())
        all_samples: list[float] = []
        for samples in self.durations.values():
            all_samples.extend(samples)
        all_samples.sort()
        return {
            "started_at": self.started_at.isoformat(),
            "uptime_seconds": round((datetime.now(timezone.utc) - self.started_at).total_seconds(), 3),
            "requests_total": total,
            "errors_5xx": errors_5xx,
            "error_rate": round(errors_5xx / total, 4) if total else 0.0,
            "p95_ms": _percentile_ms(all_samples, 0.95),
            "routes": routes,
        }

    def format_prometheus(self) -> str:
        snap = self.snapshot()
        lines: list[str] = [
            "# HELP darsyar_uptime_seconds Seconds since process start.",
            "# TYPE darsyar_uptime_seconds gauge",
            f"darsyar_uptime_seconds {snap['uptime_seconds']}",
            "# HELP http_requests_total Total HTTP requests by method/route/status.",
            "# TYPE http_requests_total counter",
        ]
        for key, count in sorted(self.counters.items()):
            if key.startswith("http_requests_total|"):
                _, method, route, status = key.split("|", 3)
                lines.append(
                    'http_requests_total{method="%s",route="%s",status="%s"} %d'
                    % (method, route, status, count)
                )
        for name in ("http_server_errors_total", "http_client_errors_total"):
            if name in self.counters:
                lines.append(f"# TYPE {name} counter")
                lines.append(f"{name} {self.counters[name]}")
        lines.append("# HELP http_request_duration_seconds Request latency summary per route.")
        lines.append("# TYPE http_request_duration_seconds summary")
        for key, samples in sorted(self.durations.items()):
            method, route = key.split("|", 1)
            ordered = sorted(samples)
            count = len(ordered)
            total_s = sum(ordered)
            labels = f'method="{method}",route="{route}"'
            for q in (0.5, 0.95, 0.99):
                lines.append(
                    f'http_request_duration_seconds{{{labels},quantile="{q}"}} {_percentile_s(ordered, q)}'
                )
            lines.append(f"http_request_duration_seconds_sum{{{labels}}} {round(total_s, 6)}")
            lines.append(f"http_request_duration_seconds_count{{{labels}}} {count}")
        return "\n".join(lines) + "\n"


def _percentile_s(ordered: list[float], quantile: float) -> float:
    if not ordered:
        return 0.0
    rank = max(1, math.ceil(quantile * len(ordered)))
    return round(ordered[rank - 1], 6)


def _percentile_ms(ordered: list[float], quantile: float) -> float:
    return round(_percentile_s(ordered, quantile) * 1000.0, 2)


metrics = MetricsRegistry()


def metrics_access_allowed(token_setting: str | None, provided: str | None, *, is_production: bool) -> bool:
    """Constant-time token gate for ``GET /metrics`` (Phase 14 — T14.4)."""
    expected = (token_setting or "").strip()
    if expected:
        return hmac.compare_digest(expected, (provided or "").strip()) and bool(provided)
    return not is_production


async def metrics_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    route = request.scope.get("route")
    route_path = getattr(route, "path", None) or "unmatched"
    metrics.observe_request(
        method=request.method,
        route=route_path,
        status=response.status_code,
        seconds=elapsed,
    )
    return response
