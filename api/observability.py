import os
import logging
from datetime import datetime
from pythonjsonlogger import jsonlogger
from prometheus_client import Counter, Histogram, Gauge

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

# ── METRICS ──────────────────────────────────────────────────────────────────

# API
API_REQUESTS = Counter("perpetua_api_requests_total", "Total API Requests", ["endpoint", "method", "status"])
API_LATENCY = Histogram("perpetua_api_latency_seconds", "API Latency", ["endpoint"])
RATE_LIMITED_REQUESTS = Counter("perpetua_rate_limited_requests_total", "Rate-limited API requests")
AUTH_FAILURES = Counter("perpetua_auth_failures_total", "Authentication failures")
AUTHZ_FAILURES = Counter("perpetua_authz_failures_total", "Authorization failures")

# Workflow
WORKFLOW_STARTS = Counter("perpetua_workflow_starts_total", "Total workflows started", ["workflow_type"])
WORKFLOW_COMPLETIONS = Counter("perpetua_workflow_completions_total", "Total workflows completed", ["workflow_type"])
WORKFLOW_FAILURES = Counter("perpetua_workflow_failures_total", "Total workflows failed", ["workflow_type"])
WORKFLOW_CANCELLATIONS = Counter("perpetua_workflow_cancellations_total", "Total workflows cancelled", ["workflow_type"])
WORKFLOW_RETRIES = Counter("perpetua_workflow_retries_total", "Total workflow retries", ["workflow_type"])
WORKFLOW_REPLAY_DURATION = Histogram("perpetua_workflow_replay_duration_seconds", "Workflow replay duration", ["workflow_type"])
ACTIVE_WORKFLOWS = Gauge("perpetua_active_workflows", "Currently active executions")

# Activities
ACTIVITY_STARTS = Counter("perpetua_activity_starts_total", "Total activity starts", ["activity_type"])
ACTIVITY_COMPLETIONS = Counter("perpetua_activity_completions_total", "Total activity completions", ["activity_type"])
ACTIVITY_FAILURES = Counter("perpetua_activity_failures_total", "Total activity failures", ["activity_type"])
ACTIVITY_RETRIES = Counter("perpetua_activity_retries_total", "Total activity retries", ["activity_type"])
ACTIVITY_LATENCY = Histogram("perpetua_activity_latency_seconds", "Activity execution duration", ["activity_type"])

# Signals
SIGNALS_RECEIVED = Counter("perpetua_signals_received_total", "Signals received", ["signal_name"])
SIGNALS_CONSUMED = Counter("perpetua_signals_consumed_total", "Signals consumed", ["signal_name"])
BUFFERED_SIGNALS = Gauge("perpetua_buffered_signals", "Buffered signals")
REJECTED_SIGNALS = Counter("perpetua_signals_rejected_total", "Rejected signals")

# Timers
TIMERS_SCHEDULED = Counter("perpetua_timers_scheduled_total", "Timers scheduled")
TIMERS_FIRED = Counter("perpetua_timers_fired_total", "Timers fired")
TIMER_LATENCY = Histogram("perpetua_timer_latency_seconds", "Timer firing latency")

# Billing
CHECKOUT_REQUESTS = Counter("perpetua_checkout_requests_total", "Checkout requests")
ACTIVE_SUBSCRIPTIONS = Gauge("perpetua_active_subscriptions", "Active subscriptions", ["plan_tier"])
QUOTA_EXCEEDED = Counter("perpetua_quota_exceeded_total", "Quota exceeded blocks")
STRIPE_WEBHOOK_FAILURES = Counter("perpetua_stripe_webhook_failures_total", "Stripe webhook failures")

# Database
DB_QUERY_LATENCY = Histogram("perpetua_db_query_latency_seconds", "Database query latency")
DB_CONN_POOL_UTILIZATION = Gauge("perpetua_db_conn_pool_utilization", "DB Connection Pool utilization")
DB_CONNECTION_ERRORS = Counter("perpetua_db_connection_errors_total", "Health/readiness probe failures caused by DB errors")
DB_TX_DURATION = Histogram("perpetua_db_tx_duration_seconds", "Database transaction duration")


# ── LOGGING ──────────────────────────────────────────────────────────────────

class SecretRedactingJsonFormatter(jsonlogger.JsonFormatter):
    """JSON formatter that redacts secrets and extracts OTEL trace IDs."""
    
    def process_log_record(self, log_record):
        # Extract trace context
        span = trace.get_current_span()
        if span and span.get_span_context().is_valid:
            log_record["trace_id"] = trace.format_trace_id(span.get_span_context().trace_id)
            log_record["span_id"] = trace.format_span_id(span.get_span_context().span_id)
        
        # Redact secrets
        sensitive_keys = {"password", "secret", "token", "authorization", "api_key", "stripe_secret"}
        
        for k, v in list(log_record.items()):
            if any(s in k.lower() for s in sensitive_keys):
                log_record[k] = "***REDACTED***"
                
        # Remap standard fields
        log_record["severity"] = log_record.get("levelname", "INFO")
        log_record["timestamp"] = datetime.utcnow().isoformat()
        
        return super().process_log_record(log_record)

def setup_logging(service_name: str = "perpetua"):
    log_level = logging.getLevelName(os.environ.get("LOG_LEVEL", "INFO").upper())
    handler = logging.StreamHandler()
    
    # Always use JSON in production to meet the requirement
    formatter = SecretRedactingJsonFormatter(
        '%(timestamp)s %(severity)s %(name)s %(message)s'
    )
    handler.setFormatter(formatter)
    
    logging.root.setLevel(log_level)
    logging.root.handlers = [handler]
    
    return logging.getLogger(service_name)


# ── OPENTELEMETRY ────────────────────────────────────────────────────────────

def setup_telemetry(service_name: str, app=None, engine=None):
    """Initialize OpenTelemetry tracing and instruments."""
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    
    # Export to OTLP when an endpoint is configured. Console export must be
    # opted into explicitly (PERPETUA_OTEL_CONSOLE=1) — it floods stdout and is
    # only useful for local trace debugging.
    otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if otlp_endpoint:
        exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
    elif os.environ.get("PERPETUA_OTEL_CONSOLE") == "1":
        exporter = ConsoleSpanExporter()
    else:
        exporter = None

    if exporter is not None:
        processor = BatchSpanProcessor(exporter)
        provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)
    
    if app:
        FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
    
    if engine:
        SQLAlchemyInstrumentor().instrument(
            engine=engine,
            tracer_provider=provider
        )
