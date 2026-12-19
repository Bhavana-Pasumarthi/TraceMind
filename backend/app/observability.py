"""Small dependency-free Prometheus text metrics for the local API.

Memory is bounded: latencies go into fixed histogram buckets and request counts
are keyed by the *route template* (``/api/incidents/{incident_id}``), never the raw
path, so neither grows with traffic or with attacker-chosen URLs.
"""

from collections import Counter
from threading import Lock

BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
INVESTIGATION_ROUTE = ("POST", "/api/incidents/{incident_id}/investigations")
UNMATCHED = "unmatched"

_lock = Lock()
_request_count: Counter[tuple[str, str, str]] = Counter()
_bucket_counts = [0] * len(BUCKETS)  # per-bucket (non-cumulative) observation counts
_latency_count = 0
_latency_sum = 0.0
_investigations: Counter[str] = Counter()


def _investigation_outcome(status: int) -> str:
    if status in (200, 201):
        return "completed"
    return {409: "conflict", 504: "timeout"}.get(status, "rejected" if status < 500 else "error")


def record_request(method: str, route: str | None, status: int, elapsed: float) -> None:
    """Record one request; ``route`` is the matched template or None if unmatched."""
    global _latency_count, _latency_sum
    route = route or UNMATCHED
    with _lock:
        _request_count[(method, route, str(status))] += 1
        _latency_count += 1
        _latency_sum += elapsed
        for index, bound in enumerate(BUCKETS):
            if elapsed <= bound:
                _bucket_counts[index] += 1
                break
        if (method, route) == INVESTIGATION_ROUTE:
            _investigations[_investigation_outcome(status)] += 1


def reset_metrics() -> None:
    """Clear all counters (used by tests)."""
    global _latency_count, _latency_sum
    with _lock:
        _request_count.clear()
        _investigations.clear()
        _bucket_counts[:] = [0] * len(BUCKETS)
        _latency_count = 0
        _latency_sum = 0.0


def prometheus_metrics() -> str:
    with _lock:
        counts = dict(_request_count)
        buckets = list(_bucket_counts)
        total, latency_sum = _latency_count, _latency_sum
        investigations = dict(_investigations)
    lines = [
        "# HELP tracemind_http_requests_total Total HTTP requests",
        "# TYPE tracemind_http_requests_total counter",
    ]
    lines.extend(
        f'tracemind_http_requests_total{{method="{m}",path="{p}",status="{s}"}} {v}'
        for (m, p, s), v in sorted(counts.items())
    )
    lines.extend([
        "# HELP tracemind_http_request_duration_seconds HTTP request duration",
        "# TYPE tracemind_http_request_duration_seconds histogram",
    ])
    cumulative = 0
    for bound, count in zip(BUCKETS, buckets, strict=True):
        cumulative += count
        lines.append(
            f'tracemind_http_request_duration_seconds_bucket{{le="{bound}"}} {cumulative}'
        )
    lines.extend([
        f'tracemind_http_request_duration_seconds_bucket{{le="+Inf"}} {total}',
        f"tracemind_http_request_duration_seconds_count {total}",
        f"tracemind_http_request_duration_seconds_sum {latency_sum:.6f}",
        "# HELP tracemind_investigations_total Investigation requests by outcome",
        "# TYPE tracemind_investigations_total counter",
    ])
    lines.extend(
        f'tracemind_investigations_total{{outcome="{outcome}"}} {count}'
        for outcome, count in sorted(investigations.items())
    )
    return "\n".join(lines) + "\n"
