# Networking, IAM Security, Direct VPC Egress & Secrets

## 1. Service Accounts & IAM

- **Dedicated least-privilege Service Account per service**: Never run production Cloud Run services under the default Compute Engine service account (`<project>-compute@developer.gserviceaccount.com`), which often carries overly broad `Editor` permissions.
- **Use Application Default Credentials (ADC)**: GCP Go clients (`spanner`, `bigquery`, `pubsub`, `secretmanager`) automatically authenticate via the Cloud Run metadata server. Never bake service account JSON keys into images or mount them as secrets.
- **Authenticate internal services with IAM**: Deploy private services with `--no-allow-unauthenticated` and grant `roles/run.invoker` only to the specific caller service accounts.

### Private Service-to-Service Calls in Go
Use `google.golang.org/api/idtoken` to fetch and auto-refresh OIDC identity tokens whose `audience` is the target Cloud Run service URL:

```go
// Initialize once at startup (reuses token cache & HTTP transport)
client, err := idtoken.NewClient(ctx, targetServiceURL)
if err != nil {
    return fmt.Errorf("create idtoken client: %w", err)
}
// Use client.Do(req) — Authorization: Bearer <OIDC token> is injected automatically.
```

## 2. Ingress Controls

Set `ingress` explicitly on every service:
- **`internal`**: Only reachable from VPC networks / Shared VPC / Eventarc / Pub/Sub in the same project or VPC-SC perimeter. Default choice for internal microservices.
- **`internal-and-cloud-load-balancing`**: Reachable internally and via an external Application Load Balancer (for Cloud Armor WAF, custom domains, IAP).
- **`all`**: Publicly reachable via `*.run.app` — use only when intentionally public (and consider disabling the default `*.run.app` URL if fronted by a Load Balancer).

## 3. Direct VPC Egress

When a Cloud Run service needs private VPC access (e.g., Memorystore, Cloud SQL private IP, internal GKE/VM services, or Cloud NAT static outbound IP), prefer **Direct VPC egress** over legacy Serverless VPC Access connectors (lower latency, higher throughput, no connector VM cost).

### Direct VPC Egress Best Practices
- **Use `private-ranges-only` egress** unless you specifically need all internet traffic routed through a VPC firewall or Cloud NAT static IP (`all-traffic`).
- **Monitor subnet IP capacity**: Each active Cloud Run instance consumes IP addresses from the configured subnet. Monitor `run.googleapis.com/container/instance_count` and size the subnet generously (consider non-RFC 1918 ranges like `100.64.0.0/16` / RFC 6598 if RFC 1918 space is tight).
- **Direct VPC + Cloud NAT startup latency**: When routing through Cloud NAT for static outbound IPs, configure a forgiving **HTTP startup probe** with adequate retries/timeouts so cold starts don't fail while network paths warm up.

## 4. Secrets Management

- **Use Secret Manager integration** (mounted as volume files or injected as env vars) rather than plain-text env vars or hardcoded config.
- **Mounted secret volumes vs. env vars**:
  - Mounted files (`/secrets/api_key`) keep secrets out of `os.Environ()` (preventing accidental env dumps) and allow reading updated versions on `latest` without redeploying.
  - **Pin explicit secret versions** (e.g., `:3`) in production when you want immutable, rollback-safe revisions instead of surprise `:latest` rotations.

## 5. HTTP/2 & gRPC Services

- Enable **HTTP/2 end-to-end** (`--use-http2` / port name `h2c` in YAML/Terraform) for gRPC services or high-concurrency HTTP/2 workloads.
- Cloud Run terminates TLS at the Google Front End and forwards cleartext HTTP/2 (`h2c`) to your Go server on `PORT`. Use `golang.org/x/net/http2/h2c` (or standard `grpc.NewServer()`) to serve `h2c` cleanly.
- Remember Cloud Run enforces a **32 MB request/response limit** for HTTP/1.1 (streaming HTTP/2 / gRPC removes the 32 MB streaming body cap).
