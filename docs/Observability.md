# Observability

Perpetua comes with built-in observability features designed for production environments.

## OpenTelemetry
We support exporting metrics and traces via OpenTelemetry. Configure the endpoint using the `OTEL_EXPORTER_OTLP_ENDPOINT` environment variable.

## Prometheus
Prometheus metrics are exposed at `/metrics` when `PROMETHEUS_ENABLED=true` is set.

## Logging
Logging levels can be configured via the `LOG_LEVEL` environment variable.
