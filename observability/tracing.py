"""OpenTelemetry-inspired structured tracing with automated privacy sanitization.

Enforces zero secrets and redacted media content in trace spans (Regla 19 & 20 / Phase 7).
"""

import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import wraps
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from observability.privacy import PrivacyGuard


class TraceContext(BaseModel):
    """Context holding distributed tracing identifiers."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    trace_id: str = Field(..., description="32-char hex trace ID.")
    span_id: str = Field(..., description="16-char hex span ID.")
    parent_span_id: str | None = Field(None, description="Parent span ID if nested.")
    project_id: str | None = Field(None, description="Associated project identifier.")
    timeline_version: int | None = Field(None, description="Associated timeline version.")


class TraceEvent(BaseModel):
    """Timestamped event within a trace span."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(..., description="Event name.")
    timestamp: str = Field(..., description="ISO 8601 timestamp.")
    attributes: dict[str, Any] = Field(default_factory=dict, description="Sanitized attributes.")


class TraceSpan(BaseModel):
    """Structured representation of a trace span."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Span operation name.")
    context: TraceContext = Field(..., description="Tracing context.")
    start_time: str = Field(..., description="Start timestamp in ISO 8601.")
    end_time: str | None = Field(None, description="End timestamp in ISO 8601.")
    status: str = Field("OK", description="Span status: OK or ERROR.")
    attributes: dict[str, Any] = Field(
        default_factory=dict, description="Sanitized span attributes."
    )
    events: list[TraceEvent] = Field(default_factory=list, description="Recorded events.")

    def add_event(self, name: str, attributes: dict[str, Any] | None = None) -> None:
        """Add a sanitized event to the span."""
        clean_attrs = PrivacyGuard.sanitize_value(attributes or {})
        if not isinstance(clean_attrs, dict):
            clean_attrs = {"value": clean_attrs}
        self.events.append(
            TraceEvent(
                name=name,
                timestamp=datetime.now(UTC).isoformat(),
                attributes=clean_attrs,
            )
        )


class Tracer:
    """In-memory tracer manager for structured observability."""

    _spans: list[TraceSpan] = []
    _current_context: TraceContext | None = None

    @classmethod
    def start_span(
        cls,
        name: str,
        attributes: dict[str, Any] | None = None,
        parent_context: TraceContext | None = None,
        project_id: str | None = None,
        timeline_version: int | None = None,
    ) -> TraceSpan:
        """Start a new trace span with automatic data sanitization."""
        parent = parent_context or cls._current_context
        trace_id = parent.trace_id if parent else uuid.uuid4().hex
        parent_span_id = parent.span_id if parent else None
        span_id = uuid.uuid4().hex[:16]

        ctx = TraceContext(
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
            project_id=project_id or (parent.project_id if parent else None),
            timeline_version=timeline_version or (parent.timeline_version if parent else None),
        )

        clean_attrs = PrivacyGuard.sanitize_value(attributes or {})
        if not isinstance(clean_attrs, dict):
            clean_attrs = {"value": clean_attrs}

        span = TraceSpan(
            name=name,
            context=ctx,
            start_time=datetime.now(UTC).isoformat(),
            attributes=clean_attrs,
        )
        cls._current_context = ctx
        return span

    @classmethod
    def end_span(cls, span: TraceSpan, status: str = "OK") -> TraceSpan:
        """End a trace span and record it in memory."""
        span.end_time = datetime.now(UTC).isoformat()
        span.status = status
        cls._spans.append(span)
        if cls._current_context and cls._current_context.span_id == span.context.span_id:
            cls._current_context = None
        return span

    @classmethod
    def get_completed_spans(cls) -> list[TraceSpan]:
        """Retrieve all completed trace spans."""
        return list(cls._spans)

    @classmethod
    def clear(cls) -> None:
        """Clear recorded spans and reset context."""
        cls._spans.clear()
        cls._current_context = None


@contextmanager
def trace_span(
    name: str, attributes: dict[str, Any] | None = None
) -> Generator[TraceSpan, None, None]:
    """Context manager for tracing code blocks with automated sanitization."""
    span = Tracer.start_span(name=name, attributes=attributes)
    try:
        yield span
        Tracer.end_span(span, status="OK")
    except Exception as e:
        span.add_event("exception", {"error": str(e), "type": type(e).__name__})
        Tracer.end_span(span, status="ERROR")
        raise


def traced(name: str | None = None, **default_attrs: Any) -> Callable[[Any], Any]:
    """Function decorator for automatic tracing and privacy sanitization."""

    def decorator(func: Callable[[Any], Any]) -> Callable[[Any], Any]:
        span_name = name or func.__name__

        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            attrs = {**default_attrs, "func_name": func.__name__}
            with trace_span(name=span_name, attributes=attrs) as span:
                result = func(*args, **kwargs)
                span.add_event("completed", {"has_result": result is not None})
                return result

        return wrapper

    return decorator
