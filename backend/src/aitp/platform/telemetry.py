"""JSON logs, traces and metrics, all tied together by the correlation ID."""

import json
import logging
import sys
from contextvars import ContextVar

from opentelemetry import propagate, trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Gauge, Histogram

from aitp.config import get_settings

correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")
tracer = trace.get_tracer("aitp")

EVENTS = Counter("aitp_events_total", "Messages handled", ["consumer", "type", "outcome"])
EVENT_SECONDS = Histogram("aitp_event_handling_seconds", "Handler time", ["consumer"])
EVENT_LAG = Histogram(
    "aitp_event_lag_seconds",
    "Time from event creation to handling",
    ["consumer"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 15, 60),
)
TRANSITIONS = Counter("aitp_transitions_total", "State transitions", ["from_state", "to_state"])
OUTBOX_WAITING = Gauge("aitp_outbox_waiting", "Messages not yet published")
OUTBOX_OLDEST = Gauge("aitp_outbox_oldest_seconds", "Age of the oldest message not yet published")
DEAD_LETTERS = Gauge("aitp_dead_letters_open", "Failed messages nobody has replayed")
OPEN_BREAKS = Gauge("aitp_reconciliation_breaks_open", "Reconciliation breaks not resolved")
RECONCILED_AT = Gauge("aitp_reconciliation_last_success_timestamp_seconds", "When matching last finished")
HTTP_SECONDS = Histogram("aitp_http_seconds", "Request time", ["method", "route", "status"])
AI_TOOLS = Counter("aitp_ai_tool_calls_total", "Assistant tool calls", ["tool", "outcome"])
AI_MODEL_CALLS = Counter("aitp_ai_model_calls_total", "Language model calls", ["kind", "outcome"])
AI_COST = Counter("aitp_ai_cost_usd_total", "Estimated cost of language model calls")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span().get_span_context()
        body = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": correlation_id.get() or None,
            "trace_id": format(span.trace_id, "032x") if span.is_valid else None,
        }
        body.update(getattr(record, "fields", {}))
        if record.exc_info:
            body["error"] = self.formatException(record.exc_info)
        return json.dumps({k: v for k, v in body.items() if v is not None}, default=str)


def setup(service: str) -> None:
    settings = get_settings()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=settings.log_level, handlers=[handler], force=True)
    logging.getLogger("httpx").setLevel("WARNING")
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    if settings.otel_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_endpoint)))
    trace.set_tracer_provider(provider)


def trace_headers() -> dict[str, str]:
    carrier: dict[str, str] = {}
    propagate.inject(carrier)
    return carrier


def context_from(headers: dict[str, str]):
    return propagate.extract(headers)
