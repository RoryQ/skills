# Cloud Run (Go) Code & Config Review Checklist

Use this checklist when reviewing PRs, commits, or diffs that touch Go Cloud Run services/jobs/worker pools, `Dockerfile`s, or Cloud Run Terraform / YAML / `gcloud` configs.

## Severity Levels

- **Critical (Must Fix)**: Security/IAM exposure, leaked secrets, dropped requests on shutdown, runaway scaling/OOM, or broken liveness probes causing restart storms.
- **High (Performance & Reliability)**: Slow cold starts, unmanaged background goroutines, missing timeouts/scaling caps, bloated images, or VPC IP exhaustion risk.
- **Medium (Maintainability & Observability)**: Unstructured logging, missing trace correlation, unpinned base images/secrets, or minor config hygiene.

---

## Critical Checks

- [ ] **Default Compute Engine Service Account or overly broad IAM**: Does the service omit a dedicated least-privilege `service_account`? Does it bake JSON key files into the image?
- [ ] **Unintended public access**: Is `allUsers` / `--allow-unauthenticated` or `ingress = all` granted on an internal service that should require IAM auth and `internal` ingress?
- [ ] **Secrets in plain-text env vars or Dockerfiles**: Are API keys, DB passwords, or tokens passed as plain env vars or `ARG`/`ENV` instead of Secret Manager?
- [ ] **External dependency checks inside a Liveness probe**: Does the liveness endpoint query Spanner/BigQuery/external APIs (risking cascading instance restart storms during brief downstream blips)?
- [ ] **Missing `SIGTERM` graceful shutdown**: Does `main()` call `http.ListenAndServe` directly without catching `SIGTERM` and calling `server.Shutdown` within ~9s (dropping in-flight requests on scale-down)?
- [ ] **Unmanaged background goroutines after HTTP response**: Under request-based billing, does a handler spawn fire-and-forget goroutines that outlive the HTTP response (stalled/killed when CPU throttles)?
- [ ] **Root container or shell-heavy image**: Does the `Dockerfile` run as `root` or ship a full OS/toolchain image instead of a multi-stage `distroless:nonroot` / `scratch` Go binary?

## High Checks

- [ ] **Missing `max-instances` or unbounded DB pool math**: Can `max-instances × db-pool-size` exhaust downstream connection limits or budgets?
- [ ] **Missing `PORT` binding**: Is the server hardcoding a port instead of reading `os.Getenv("PORT")` (default `8080`)?
- [ ] **Request timeout mismatch**: Is Cloud Run's `timeout` aligned with Go's `http.Server` timeouts and downstream `r.Context()` deadlines?
- [ ] **Heavy `init()` or blocking cold-start work**: Is package `init()` or pre-listen startup doing slow network calls? Is Startup CPU Boost enabled?
- [ ] **Legacy Serverless VPC Access connector in new configs**: Should new VPC configs use **Direct VPC egress** instead, with `private-ranges-only` and adequate subnet IP sizing?
- [ ] **Unbounded `/tmp` writes**: Does the service write large temp files without `defer os.Remove(...)` (consuming container RAM and causing OOM kills)?
- [ ] **Missing `idtoken.NewClient` reuse**: Is a private service-to-service caller creating a new `idtoken` HTTP client per request instead of reusing one at startup?
- [ ] **gRPC without HTTP/2 (`h2c`)**: Is a gRPC service missing `--use-http2` / `h2c` port config?

## Medium Checks

- [ ] **Unstructured or unmapped logs**: Is the service using `log.Printf` or plain text instead of single-line JSON (`log/slog`) with `severity`, `message`, and `logging.googleapis.com/trace`?
- [ ] **Unpinned base image or `:latest` secrets**: Are production Docker base images and Secret Manager versions pinned for reproducible rollbacks?
- [ ] **Missing `.dockerignore`**: Is `.git`, local test data, or `.env` leaking into Docker build context?
- [ ] **Concurrency vs. workload shape**: Is default `concurrency = 80` left on a CPU- or memory-heavy endpoint (image/PDF/ML) that should use lower concurrency?

## Feature-Specific Checks (When Applicable)

### Jobs, Worker Pools & Sidecars
- [ ] **Sidecar `depends_on` without startup probe**: Does every sidecar dependency define a startup probe?
- [ ] **Non-idempotent Cloud Run Job**: Can a retried task (`CLOUD_RUN_TASK_ATTEMPT`) duplicate side effects or fail to partition via `CLOUD_RUN_TASK_INDEX`?
- [ ] **Worker Pool missing `SIGTERM` drain**: Does a Worker Pool consumer stop pulling and flush/ack in-flight messages on `SIGTERM`?

---

## Review Output Format

Structure Cloud Run code/config reviews concisely:

```markdown
### Summary
<1-2 sentence overview of the change and overall reliability/security/cost risk>

### Findings

#### Critical
- **`path/to/file.go:42`** — <Issue title>: <Why this causes outages, security exposure, or dropped requests on Cloud Run>. **Fix**: <Concrete code, Dockerfile, or config change>.

#### High
- ...

#### Medium
- ...

### Verified / Looks Good
- <Brief note on good Cloud Run practices observed, e.g. distroless nonroot image, 9s SIGTERM drain, Direct VPC egress>
```

If there are no findings in a severity tier, omit that tier.
