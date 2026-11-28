# Scaling, Probes, Timeouts & Observability

## 1. Billing Mode & CPU Allocation

- **Request-based billing (default)**: CPU is allocated only while processing requests (plus startup/shutdown). Best for spiky or idle HTTP/gRPC APIs. **Never run post-response background work** in this mode.
- **Instance-based billing (`--no-cpu-throttling`)**: CPU remains allocated for the entire instance lifetime. Use only if an HTTP service legitimately needs background threads (e.g., periodic cache refresh) — for pure background consumers with no HTTP API, prefer a **Cloud Run Worker Pool** instead.

## 2. Scaling, Concurrency & Timeouts

- **`max-instances`**: Always set an explicit ceiling to protect downstream databases/APIs and cap runaway spend.
- **`concurrency`**: Default is `80`. Go handles high concurrency efficiently for I/O-bound handlers, so `80` (or higher) is often great — **lower it** (e.g., `10–20` or `1`) for CPU-bound or memory-heavy endpoints (PDF rendering, image processing, large in-memory aggregations) to avoid OOM kills and tail-latency spikes.
- **Request `timeout`**: Default is 300s (max 3600s). Set it to a realistic upper bound for your API (e.g., `30s–60s` for synchronous REST/gRPC APIs), and align Go's `http.Server` timeouts and downstream `context.WithTimeout` slightly below it so you return clean `504`/error responses before Cloud Run cuts the connection.
- **Design for at-least-once / retries**: Clients, Cloud Tasks, and Pub/Sub push subscriptions will retry timed-out or `5xx` requests — keep write endpoints idempotent.

## 3. Startup & Liveness Probes

- **Startup probe**: Tells Cloud Run when the container is ready to receive traffic (especially important when initializing DB connections, loading caches, using Direct VPC + Cloud NAT, or running sidecars).
  - Serve a lightweight `/healthz` or `/readyz` endpoint that returns `200 OK` once initialization completes.
- **Liveness probe**: Detects deadlocked/wedged processes and restarts the container.
  - **Do NOT check external dependencies (Spanner, BigQuery, downstream APIs) in a liveness probe!** If a downstream DB has a brief hiccup, checking it in a liveness probe triggers a cascading restart storm across all your Cloud Run instances.

## 4. Structured Logging (`log/slog`) & Trace Correlation

Cloud Run automatically parses single-line JSON written to `stdout` into Cloud Logging's `jsonPayload`, mapping `severity`, `message`, and `logging.googleapis.com/trace` to native fields.

```go
func newCloudRunLogger() *slog.Logger {
    return slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{
        Level: slog.LevelInfo,
        ReplaceAttr: func(_ []string, a slog.Attr) slog.Attr {
            switch a.Key {
            case slog.LevelKey:
                a.Key = "severity"
                if lvl, ok := a.Value.Any().(slog.Level); ok && lvl == slog.LevelWarn {
                    a.Value = slog.StringValue("WARNING")
                }
            case slog.MessageKey:
                a.Key = "message"
            case slog.SourceKey:
                a.Key = "logging.googleapis.com/sourceLocation"
            }
            return a
        },
    }))
}
```

### Correlating Logs with Cloud Trace
Extract the trace ID from the incoming `X-Cloud-Trace-Context` header (`<TRACE_ID>/<SPAN_ID>;o=<TRACE_TRUE>`) and attach `logging.googleapis.com/trace` to a request-scoped logger:

```go
func traceAttr(projectID, header string) slog.Attr {
    traceID, _, _ := strings.Cut(header, "/")
    if traceID == "" || projectID == "" {
        return slog.Attr{}
    }
    return slog.String(
        "logging.googleapis.com/trace",
        fmt.Sprintf("projects/%s/traces/%s", projectID, traceID),
    )
}
```

- **Never log secrets, tokens, or PII** in structured log fields.
- **Write to `stdout`/`stderr` only** — don't ship logs to local files on disk (consumes memory and isn't collected automatically).
- **OpenTelemetry**: For distributed tracing/metrics across services, export OTLP to Cloud Trace / Cloud Monitoring (or an OpenTelemetry Collector sidecar) and flush exporters during the `SIGTERM` shutdown hook.
