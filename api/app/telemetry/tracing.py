"""Traces and metrics, sent to Application Insights when a connection string is set.

Without one, every call here does nothing. Nothing a user types may be put in a
span, metric or log line; use the keyword hash instead.
"""
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import metrics, trace
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

_tracer = trace.get_tracer("app")
_meter = metrics.get_meter("app")

# Names follow the design, section 10.
first_content = _meter.create_histogram("map.time_to_first_content", unit="s")
complete = _meter.create_histogram("map.time_to_complete", unit="s")
failed = _meter.create_counter("map.failed")
input_tokens = _meter.create_counter("llm.input_tokens")
output_tokens = _meter.create_counter("llm.output_tokens")
cache_hit = _meter.create_histogram("retrieval.cache_hit")  # 0 or 1, so the average is the rate

_configured = False


def configure(connection_string: str) -> bool:
    """Start exporting. Must run before the FastAPI app is created."""
    global _configured
    if not connection_string or _configured:
        return _configured
    from azure.monitor.opentelemetry import configure_azure_monitor

    configure_azure_monitor(
        connection_string=connection_string,
        logger_name="app",  # our log lines only
        # Off because it records whole URLs, and OpenAlex URLs contain the search terms.
        instrumentation_options={"httpx": {"enabled": False}, "httpx2": {"enabled": False}},
    )
    _configured = True
    return True


@contextmanager
def span(name: str, attributes: dict | None = None,
         kind: SpanKind = SpanKind.INTERNAL) -> Iterator[Span]:
    """A span that records only the type of an error, never its message."""
    with _tracer.start_as_current_span(
        name, kind=kind, attributes=attributes, record_exception=False,
        set_status_on_exception=False,
    ) as current:
        try:
            yield current
        except Exception as err:
            current.set_status(Status(StatusCode.ERROR, type(err).__name__))
            raise


def set_error(current: Span, reason: str) -> None:
    current.set_status(Status(StatusCode.ERROR, reason))


def mark_failed(current: Span, reason: str) -> None:
    """The stream has already returned 200, so failures need their own signal."""
    current.set_status(Status(StatusCode.ERROR, reason))
    failed.add(1, {"reason": reason})
