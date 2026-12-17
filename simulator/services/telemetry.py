"""
Structured event emission for the simulated services.

These services don't write to Postgres themselves — the Phase 4/5
generators run load against them and translate what happens (responses,
latencies, errors) into `logs`/`metrics`/`traces` rows. What matters at
this stage is that every service emits *structured*, *consistent* events
(not free-text print statements) so that translation is straightforward
and doesn't require parsing log prose.

`emit_log` shape intentionally mirrors the `logs` table's columns
(service, level, endpoint, error_type, message, request_id, trace_id)
so Phase 4 can map fields 1:1 instead of guessing.
"""

import json
import random
import sys
import time
import uuid


_listeners: list = []
_deterministic = False
_id_counter = 0
_clock: float | None = None
_random_state = None


def register_listener(fn) -> None:
    """Receive each structured log and span dict. Existing stdout emission stays."""
    _listeners.append(fn)


def unregister_listener(fn) -> None:
    if fn in _listeners:
        _listeners.remove(fn)


def begin_deterministic(seed: int, start_timestamp: float) -> None:
    """Make request ids and log timestamps repeatable for a seeded demo run.

    Span durations still use the real clock so injected sleeps remain visible.
    """
    global _deterministic, _id_counter, _clock, _random_state
    _random_state = random.getstate()
    random.seed(seed)
    _deterministic = True
    _id_counter = 0
    _clock = start_timestamp


def end_deterministic() -> None:
    global _deterministic, _clock, _random_state
    _deterministic = False
    _clock = None
    if _random_state is not None:
        random.setstate(_random_state)
        _random_state = None


def now() -> float:
    global _clock
    if _deterministic and _clock is not None:
        _clock += 0.001
        return _clock
    return time.time()


def new_request_id() -> str:
    global _id_counter
    if _deterministic:
        _id_counter += 1
        return f"req_{_id_counter:012d}"
    return f"req_{uuid.uuid4().hex[:12]}"


def new_trace_id() -> str:
    global _id_counter
    if _deterministic:
        _id_counter += 1
        return f"trace_{_id_counter:012d}"
    return f"trace_{uuid.uuid4().hex[:12]}"


def emit_log(
    service: str,
    level: str,
    message: str,
    request_id: str | None = None,
    trace_id: str | None = None,
    endpoint: str | None = None,
    error_type: str | None = None,
) -> None:
    """Write one structured JSON log line to stdout."""
    event = {
        "timestamp": now(),
        "service": service,
        "level": level,
        "endpoint": endpoint,
        "error_type": error_type,
        "message": message,
        "request_id": request_id,
        "trace_id": trace_id,
    }
    print(json.dumps(event), file=sys.stdout, flush=True)
    event_with_kind = {"kind": "log", **event}
    for fn in list(_listeners):
        fn(event_with_kind)


def emit_span(
    service: str,
    operation: str,
    trace_id: str,
    request_id: str,
    start_time: float,
    duration_ms: float,
    status: str,
) -> None:
    """Write one structured JSON trace span to stdout."""
    event = {
        "type": "span",
        "service": service,
        "operation": operation,
        "trace_id": trace_id,
        "request_id": request_id,
        "timestamp": start_time,
        "start_time": start_time,
        "duration_ms": duration_ms,
        "status": status,
    }
    print(json.dumps(event), file=sys.stdout, flush=True)
    for fn in list(_listeners):
        fn({"kind": "span", **event})
