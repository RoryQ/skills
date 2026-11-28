# Go Runtime, Containers, Cold Starts & Graceful Shutdown

## 1. Minimal, Non-Root Multi-Stage Dockerfile

Small images pull faster on cold starts and minimize CVE surface area:

```dockerfile
# syntax=docker/dockerfile:1
FROM golang:1.25 AS builder
WORKDIR /src

COPY go.mod go.sum ./
RUN go mod download

COPY . .
RUN CGO_ENABLED=0 GOOS=linux GOARCH=amd64 \
    go build -trimpath -ldflags="-s -w" -o /out/server ./cmd/server

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=builder /out/server /server
USER nonroot:nonroot
ENTRYPOINT ["/server"]
```

- **Always include `.dockerignore`** (exclude `.git`, tests, local binaries, `.env`, `node_modules`) to keep build contexts fast and avoid leaking local files.
- **Pin base image digests** (or explicit minor tags) for reproducible builds.
- **Avoid `latest` or full `ubuntu`/`debian` runtime images** for static Go binaries. `distroless/static-debian12:nonroot` already includes CA certificates and `tzdata`.

## 2. Cold Start Optimization

- **Enable Startup CPU Boost** (`--cpu-boost` / `startup_cpu_boost = true`): Temporarily gives extra CPU during container startup at minimal cost, cutting cold start latency.
- **Keep `init()` and startup lean**: Do not perform blocking network calls, large schema downloads, or heavy reflection in package `init()`.
- **Initialize clients once, lazily if rarely used**: Create core clients (Spanner, BigQuery, HTTP) once in `main()` and share across requests; lazy-init (`sync.Once`) optional clients only used by specific endpoints.
- **Use `min-instances` selectively**: Set `min-instances >= 1` only on latency-critical user-facing services where cold starts violate SLAs (remember idle min instances incur baseline cost).

## 3. Graceful Shutdown (`SIGTERM`)

Cloud Run sends `SIGTERM` when scaling down or replacing a revision and allows up to **10 seconds** before `SIGKILL`.

```go
func main() {
    port := os.Getenv("PORT")
    if port == "" {
        port = "8080"
    }

    srv := &http.Server{
        Addr:              ":" + port,
        Handler:           mux,
        ReadHeaderTimeout: 10 * time.Second,
    }

    errCh := make(chan error, 1)
    go func() {
        if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
            errCh <- err
        }
    }()

    sigCtx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
    defer stop()

    select {
    case err := <-errCh:
        slog.Error("server failed", "error", err)
        os.Exit(1)
    case <-sigCtx.Done():
        slog.Info("shutting down gracefully")
        // Leave ~1s buffer under Cloud Run's 10s SIGKILL window
        shutdownCtx, cancel := context.WithTimeout(context.Background(), 9*time.Second)
        defer cancel()

        if err := srv.Shutdown(shutdownCtx); err != nil {
            slog.Error("graceful shutdown failed", "error", err)
            _ = srv.Close()
        }
        // Close DB clients, flush telemetry/log buffers after HTTP drains
        closeDependencies(shutdownCtx)
    }
}
```

- **Close dependencies *after* `srv.Shutdown`** so in-flight requests don't fail with closed-pool errors mid-drain.
- **Never ignore `r.Context()`**: Propagate `r.Context()` into downstream RPCs/DB calls so client disconnects and timeouts cancel work immediately.

## 4. Statelessness, Memory & Concurrency

- **In-memory filesystem**: Writing temporary files to `/tmp` consumes **container RAM**. Always clean up temp files immediately (`defer os.Remove(...)`) and stream large payloads instead of buffering whole files in memory.
- **No background goroutines after response**: Under default request-based billing, Cloud Run throttles CPU to near-zero once no requests are in flight. Any fire-and-forget goroutine spawned by a handler will stall or be killed on scale-down.
- **Concurrency & thread safety**: Cloud Run sends up to `concurrency` (default 80) simultaneous requests to one Go instance. Handlers and shared caches must be race-free (`go test -race ./...`).
- **Downstream connection pool math**: Total max connections = `max-instances × pool-size-per-instance`. Always bound both `max-instances` and per-instance DB pool limits so autoscaling spikes don't exhaust Postgres/Cloud SQL connections.
- **`GOMAXPROCS`**: Go 1.25+ automatically respects Linux cgroup CPU limits. On older Go toolchains (< 1.25), use `go.uber.org/automaxprocs` so Go doesn't over-allocate OS threads based on the host machine's core count.
