"""
Small helper so every service measures and emits spans the same way,
instead of each one hand-rolling timing logic.
"""

import time
from contextlib import contextmanager

from simulator.services.telemetry import emit_log, emit_span, now


@contextmanager
def traced_operation(service: str, operation: str, trace_id: str, request_id: str):
    """
    Usage:
        with traced_operation("payment-service", "charge_card", trace_id, request_id):
            ... do work ...

    Emits a trace span on exit (status "ok" or "error" depending on
    whether an exception propagated) and, on error, an ERROR log line
    too, so both the trace and the log data types capture the failure —
    matching how a real request would show up in both systems.
    """
    start = now()
    wall_start = time.perf_counter()
    status = "ok"
    try:
        yield
    except Exception as exc:
        status = "error"
        emit_log(
            service=service,
            level="ERROR",
            message=str(exc),
            request_id=request_id,
            trace_id=trace_id,
            endpoint=operation,
            error_type=type(exc).__name__,
        )
        raise
    finally:
        duration_ms = (time.perf_counter() - wall_start) * 1000
        emit_span(
            service=service,
            operation=operation,
            trace_id=trace_id,
            request_id=request_id,
            start_time=start,
            duration_ms=duration_ms,
            status=status,
        )
