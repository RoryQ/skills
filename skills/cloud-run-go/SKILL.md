---
name: cloud-run-go
description: >-
  Best practices for building, configuring, and reviewing Go services, jobs,
  and worker pools on Google Cloud Run (Dockerfiles, Go HTTP/gRPC servers,
  Cloud Run YAML/Terraform, IAM, Direct VPC egress, scaling, probes, and
  structured logging). Use when writing or optimizing Go apps for Cloud Run,
  authoring Cloud Run Dockerfiles or deployment configs, debugging cold starts,
  graceful shutdowns, or VPC/IAM issues, or reviewing PRs that touch Cloud Run
  code or config. Not for GKE/Kubernetes, Compute Engine VMs, or general Go
  style unrelated to Cloud Run.
---

# Google Cloud Run (Go) Best Practices

Use this skill when **writing** or **reviewing** Go applications, Dockerfiles, or deployment configs (Terraform / YAML / `gcloud`) targeting Google Cloud Run.

## Reference Guides (Load On Demand)

Read only the reference files relevant to the task at hand. **Keep designs minimal**: do not introduce optional features (Worker Pools, Jobs, Sidecars, GPUs, Traffic Splitting, or Direct VPC egress) unless the task explicitly calls for them or the codebase already uses them.

### Core Guides
- **Go runtime, Dockerfiles, cold starts, `SIGTERM` shutdown & concurrency**: [runtime-and-containers.md](./references/runtime-and-containers.md)
- **Networking, Direct VPC egress, IAM auth, Secret Manager & gRPC**: [networking-and-security.md](./references/networking-and-security.md)
- **Scaling, billing modes, probes, timeouts & structured `slog` logging**: [scaling-and-observability.md](./references/scaling-and-observability.md)
- **PR & config review checklist, red flags & review output format**: [review-checklist.md](./references/review-checklist.md)
- **Canonical Google doc URLs & update metadata (for citations/refresh — do not fetch at runtime)**: [sources.md](./references/sources.md)

### Optional Feature Guides (Load Only If Task/PR Uses These Features)
- **Cloud Run Jobs, Worker Pools, Sidecars, GPUs & Traffic Splitting**: [jobs-workers-and-advanced.md](./references/jobs-workers-and-advanced.md)

## Quick Decision Table: Choosing a Cloud Run Resource

| Workload | Use | Why |
| :--- | :--- | :--- |
| HTTP / gRPC APIs, webhooks, web backends | **Cloud Run Service** | Autoscales on request load (including to zero) with managed HTTPS endpoint. |
| Batch processing, DB migrations, scheduled scripts | **Cloud Run Job** | Runs to completion and exits; supports parallel sharded tasks (`CLOUD_RUN_TASK_INDEX`) and retries. |
| Continuous pull consumers (Pub/Sub pull, Kafka, Spanner Queues) | **Cloud Run Worker Pool** | Always-allocated CPU with no inbound URL; built for non-HTTP background processing. |

## Non-Negotiable Rules (Always Enforce)

1. **Listen on `PORT` and stay stateless.** Bind `":" + os.Getenv("PORT")` (default `8080`). Never rely on local disk state across requests; the writable filesystem is in-memory and counts against container memory.
2. **Handle `SIGTERM` gracefully within 9 seconds.** Cloud Run sends `SIGTERM` and force-kills (`SIGKILL`) after 10 seconds. Stop accepting new connections, drain in-flight requests (`server.Shutdown`), and close DB/RPC clients cleanly.
3. **Never leave background goroutines running after returning an HTTP response** under request-based billing — CPU is throttled to near-zero between requests, causing stalled or dropped work. Await work within the request, offload to a queue/task, or use a Worker Pool / instance-based billing.
4. **Ship minimal, non-root, multi-stage Go images.** Build with `CGO_ENABLED=0` and `-ldflags="-s -w"`, copy into `gcr.io/distroless/static-debian12:nonroot` (or `scratch` + CA certs), and keep `.dockerignore` clean.
5. **Least-privilege Service Account + Secret Manager.** Never use the default Compute Engine service account, never bake JSON key files into images, and never store secrets in plain-text env vars or Dockerfiles.
6. **Lock down ingress and authentication by default.** Require IAM auth (`--no-allow-unauthenticated`) for internal services and restrict `ingress` (`internal` / `internal-and-cloud-load-balancing`) unless the service is intentionally public.
7. **Set explicit scaling bounds and timeouts.** Always configure `max-instances` (sized to protect downstream DB pools/quotas), `concurrency`, `timeout`, and memory/CPU limits.
8. **Emit single-line JSON logs to `stdout`.** Use `log/slog` JSON output mapped to Cloud Logging's `severity`, `message`, and `logging.googleapis.com/trace` fields so logs correlate with request traces.

## Workflow: Writing Go Services for Cloud Run

1. **Container & server lifecycle**: Use a minimal multi-stage non-root `Dockerfile`, bind `PORT`, implement `SIGTERM` graceful shutdown, and initialize shared DB/RPC clients once at startup. Consult [runtime-and-containers.md](./references/runtime-and-containers.md).
2. **Security & networking**: Use ADC with a dedicated Service Account, `idtoken.NewClient` for private service-to-service calls, Secret Manager for secrets, and Direct VPC egress only when private VPC access is needed. Consult [networking-and-security.md](./references/networking-and-security.md).
3. **Scaling & observability**: Configure `max-instances`, `concurrency`, `timeout`, Startup CPU Boost, appropriate probes, and structured `slog` JSON logging with trace correlation. Consult [scaling-and-observability.md](./references/scaling-and-observability.md).
4. **Verify**: Build and run the container locally (`docker build` + `docker run -p 8080:8080 -e PORT=8080 ...`), test `SIGTERM` (`docker stop`), verify JSON log formatting, and run `go test -race ./...` and `go vet ./...`.

## Workflow: Reviewing Cloud Run Code & Config Changes

When reviewing a PR, commit, or diff touching Go Cloud Run code, `Dockerfile`, or Cloud Run Terraform/YAML:

1. Load [review-checklist.md](./references/review-checklist.md) and scan the diff against every **Critical** and **High** check.
2. Load the relevant deep-dive reference for networking/IAM, scaling/probes, or Jobs/Worker Pools/Sidecars.
3. Report findings grouped by severity (**Critical**, **High**, **Medium**), citing exact file paths and line numbers, explaining the Cloud Run runtime/security/cost impact, and providing a concrete fix.
