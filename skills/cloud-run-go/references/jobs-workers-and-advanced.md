# Cloud Run Jobs, Worker Pools, Sidecars, GPUs & Traffic Splitting

Load this guide only when a task or PR explicitly uses Cloud Run Jobs, Worker Pools, multi-container Sidecars, GPUs, or Traffic Splitting.

## 1. Cloud Run Jobs (Batch & Migrations)

Use Cloud Run Jobs for workloads that run to completion and exit (database migrations, scheduled ETL, backfills):

- **Parallel sharded tasks**: Read `CLOUD_RUN_TASK_INDEX` (`0..N-1`) and `CLOUD_RUN_TASK_COUNT` to partition work cleanly across parallel tasks without external coordination.
- **Idempotent retries**: Tasks may be retried on failure (`CLOUD_RUN_TASK_ATTEMPT`). Make every task idempotent (e.g., deterministic upserts, checkpointing, or safe schema migrations).
- **Exit codes matter**: Return exit code `0` on success and non-zero on failure so Cloud Run triggers configured `max-retries` and alerts properly.
- **No HTTP server needed**: Unlike Services, Jobs do not listen on `PORT`.

## 2. Cloud Run Worker Pools (Continuous Background Consumers)

Use Cloud Run Worker Pools for continuous, non-HTTP background workloads (Pub/Sub pull subscribers, Kafka consumers, Spanner Queue workers):

- **No inbound URL, always-allocated CPU**: Worker Pools do not expose an HTTP endpoint and do not throttle CPU between messages.
- **Graceful `SIGTERM` drain**: Trap `SIGTERM` to stop pulling new messages, finish/ack in-flight messages (or release/nack leases cleanly) within the shutdown window, and close clients.
- **Size instance count to partition/shard count**: Avoid spinning up more worker instances than partitions/shards if your consumer protocol assigns 1 consumer per partition.

## 3. Sidecars (Multi-Container Instances)

Cloud Run supports up to 10 containers per instance sharing `localhost` and optional in-memory/GCS volumes (e.g., OpenTelemetry Collector, Auth proxy, Envoy):

- **Startup probes are mandatory for container startup order**: Whenever you declare `depends_on` between containers, every dependency container **must** define a startup probe so Cloud Run waits until it is healthy before starting the main Go container.
- **Shared memory & CPU**: All containers in an instance share the instance's total network/tmpfs considerations — allocate explicit memory/CPU limits to each sidecar so a noisy sidecar cannot OOM-kill the main Go app.

## 4. GPUs (Inference / ML Workloads)

- Pair GPU-enabled services with **Startup CPU Boost**, generous startup probes (model loading takes time), and tuned `concurrency` (often low, e.g., `1–4` depending on VRAM batching).
- Note that GPU instances have specific CPU/memory minimums (e.g., >= 4 vCPU, >= 16 GiB RAM for L4) and regional availability constraints.

## 5. Traffic Splitting & Revision Tags

- **Gradual rollouts (canary)**: Deploy with `--no-traffic` and a revision `--tag` (e.g., `canary`), verify the tagged URL, then shift traffic incrementally (`10% -> 50% -> 100%`).
- **Instant rollback**: Keep recent healthy revisions intact so rolling back is a traffic-routing change rather than a rebuild.
- **Schema compatibility**: During traffic splits, both old and new revisions serve traffic concurrently against the same Spanner/BigQuery/DB schema — always use expand-and-contract migrations.
