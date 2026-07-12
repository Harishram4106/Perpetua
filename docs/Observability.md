# Observability

## Prometheus

Each process exposes its own metrics registry — scrape all three:

| Process | Endpoint | Key metrics |
|---|---|---|
| API | `:8000/metrics` | `perpetua_api_requests_total`, `perpetua_api_latency_seconds`, `perpetua_workflow_starts_total`, `perpetua_signals_received_total`, `perpetua_active_workflows`, `perpetua_db_connection_errors_total` |
| Worker | `:9101/metrics` (`PERPETUA_WORKER_METRICS_PORT`) | `perpetua_activity_completions_total`, `perpetua_activity_failures_total` |
| Orchestrator | `:9102/metrics` (`PERPETUA_ORCHESTRATOR_METRICS_PORT`) | `perpetua_workflow_completions_total`, `perpetua_workflow_failures_total`, `perpetua_timers_fired_total`, `perpetua_signals_consumed_total` |

Alert rules live in `alerts/prometheus_alerts.yml` (validated with
`promtool check rules`) and a Grafana dashboard in
`dashboards/grafana_dashboard.json`. Both reference only metric names
that the code actually emits.

## OpenTelemetry

Traces export via OTLP when `OTEL_EXPORTER_OTLP_ENDPOINT` is set; for
local trace debugging set `PERPETUA_OTEL_CONSOLE=1` to dump spans to
stdout (off by default — it is very noisy).

## Logging

Structured JSON logs with secret redaction and trace-ID correlation.
Level via `LOG_LEVEL` (default `INFO`).
