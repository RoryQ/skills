# Upstream Sources & Verification Metadata

> **Offline-First Note**: All actionable rules are bundled in `references/*.md`.
> Agents running behind corporate firewalls must **not** attempt to fetch these
> URLs at runtime. Use these links as authoritative citations in PR reviews and
> as the source list when refreshing this skill.

- **Last Verified**: `2026-11-28`
- **Target Runtime**: Go on Google Cloud Run (Services, Jobs, Worker Pools)

## Release Feeds & Changelogs (Local Drift Checks)

| Source | URL | What to Watch |
| :--- | :--- | :--- |
| Cloud Run Release Notes (Atom feed) | https://cloud.google.com/feeds/run-release-notes.xml | New runtime features, Worker Pools, VPC egress, limits, deprecations |
| Cloud Run Release Notes (Web) | https://cloud.google.com/run/docs/release-notes | Human-readable release notes |
| Go Client Releases (`google-cloud-go`) | https://github.com/googleapis/google-cloud-go/releases | `run/v*` admin client releases |

## Documentation Mapping

### Runtime, Containers & Cold Starts ([runtime-and-containers.md](./runtime-and-containers.md))
- Container runtime contract: https://cloud.google.com/run/docs/container-contract
- General development tips & cold starts: https://cloud.google.com/run/docs/tips/general
- Go tips for Cloud Run: https://cloud.google.com/run/docs/tips/go
- Startup CPU Boost: https://cloud.google.com/run/docs/configuring/services/cpu-boost

### Networking, IAM & Secrets ([networking-and-security.md](./networking-and-security.md))
- Service-to-service authentication: https://cloud.google.com/run/docs/authenticating/service-to-service
- Ingress settings: https://cloud.google.com/run/docs/securing/ingress
- Direct VPC egress: https://cloud.google.com/run/docs/configuring/vpc-direct-vpc
- Using secrets (Secret Manager): https://cloud.google.com/run/docs/configuring/services/secrets
- HTTP/2 and gRPC: https://cloud.google.com/run/docs/configuring/http2

### Scaling, Probes & Observability ([scaling-and-observability.md](./scaling-and-observability.md))
- Billing & CPU allocation: https://cloud.google.com/run/docs/configuring/cpu-allocation
- Concurrency & max instances: https://cloud.google.com/run/docs/about-concurrency
- Health checks (startup & liveness probes): https://cloud.google.com/run/docs/configuring/healthchecks
- Structured logging & trace correlation: https://cloud.google.com/run/docs/logging

### Jobs, Worker Pools, Sidecars & Traffic ([jobs-workers-and-advanced.md](./jobs-workers-and-advanced.md))
- Cloud Run Jobs: https://cloud.google.com/run/docs/create-jobs
- Cloud Run Worker Pools: https://cloud.google.com/run/docs/worker-pools
- Multi-container sidecars: https://cloud.google.com/run/docs/deploying#sidecars
- Traffic splitting & rollbacks: https://cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration

## Refresh Checklist

When updating this skill after new upstream releases:
1. Run `python3 skills/cloud-run-go/scripts/check_updates.py` from a network-enabled machine.
2. Review relevant Google Cloud Run doc pages for changed defaults, new capabilities, or deprecations.
3. Update the affected `references/*.md` files (and `SKILL.md` if any top-level rule or decision table changes).
4. Bump `Last Verified` in this file to today's date (`YYYY-MM-DD`).
