---
name: spanner-go
description: >-
  Best practices for writing and reviewing Google Cloud Spanner code in Go
  (`cloud.google.com/go/spanner`) with GoogleSQL, DDL migrations, Spanner
  Queues, Spanner Graph (GQL), Change Streams, Full-Text/Vector Search, and
  the Spanner Emulator. Use when designing Spanner schemas, writing or
  optimizing Spanner queries, transactions, mutations, queues, graph queries,
  change streams, or search/vector queries in Go, authoring zero-downtime
  Spanner DDL migrations, testing against the Spanner Emulator, or reviewing
  PRs and diffs that touch Spanner Go code or SQL/DDL. Not for PostgreSQL-dialect
  Spanner, non-Spanner SQL databases, or general Go style unrelated to Spanner.
---

# Cloud Spanner (Go + GoogleSQL) Best Practices

Use this skill when **writing** or **reviewing** Go code using `cloud.google.com/go/spanner`, GoogleSQL queries, Spanner DDL/migrations, or Spanner Emulator tests.

## Reference Guides (Load On Demand)

Read only the reference files relevant to the task at hand. **Keep designs minimal**: do not introduce optional features (queues, graph, change streams, full-text/vector search, proto bundles, foreign keys, or extra secondary indexes) unless the task explicitly calls for them or the codebase already uses them.

### Core Guides
- **Schema design, keys, indexes, interleaving, TTL & zero-downtime DDL**: [schema-and-migrations.md](./references/schema-and-migrations.md)
- **Transactions, stale reads, lock contention, DML vs Mutations**: [transactions-and-writes.md](./references/transactions-and-writes.md)
- **Go client patterns, queries, types, errors & Emulator testing**: [queries-and-go-client.md](./references/queries-and-go-client.md)
- **PR & diff review checklist, red flags & review output format**: [review-checklist.md](./references/review-checklist.md)
- **Canonical Google doc URLs & update metadata (for citations/refresh — do not fetch at runtime)**: [sources.md](./references/sources.md)

### Optional Feature Guides (Load Only If Task/PR Uses These Features)
- **Spanner Queues**: [queues.md](./references/queues.md)
- **Spanner Graph (GQL)**: [graph.md](./references/graph.md)
- **Spanner Change Streams**: [change-streams.md](./references/change-streams.md)
- **Full-Text & Vector Search**: [search-and-vector.md](./references/search-and-vector.md)

## Quick Decision Tables

### Choosing a Read / Write Method

| Need | Use | Why |
| :--- | :--- | :--- |
| Single point lookup or single query | `client.Single()` | One-shot read-only transaction; no explicit `Close()` needed. |
| Multiple consistent reads at one timestamp | `ro := client.ReadOnlyTransaction(); defer ro.Close()` | Snapshot consistency across reads; **must** call `Close()`. |
| Read-then-write or multi-statement atomic write | `client.ReadWriteTransaction(ctx, fn)` | Automatic retry on `Aborted`; `fn` **must be idempotent**. |
| Blind write (no prior read needed) | `client.Apply(ctx, muts)` or `spanner.ApplyAtLeastOnce()` | Avoids read-lock overhead; `ApplyAtLeastOnce()` skips replay protection for idempotent `InsertOrUpdate`/`Delete`. |
| Read-your-own-writes inside a RW transaction | `txn.Update` / `txn.BatchUpdate` (DML) | Mutations (`BufferWrite`) are buffered until commit and are **not** visible to subsequent reads in the same txn. |
| Bulk backfill / SQL update (>20k mutations) | `client.PartitionedUpdate(ctx, stmt)` or chunked RW txns | Avoids transaction mutation limits (80k mutations / 100 MB) and lock buildup; PDML is at-least-once and non-atomic across partitions. |
| High-throughput bulk ingestion of independent mutation groups | `client.BatchWrite(ctx, groups)` | Atomic within each group, parallel across groups; inspect per-group `Status` for partial failures and keep mutations idempotent. |
| Stale read (non-critical freshness, analytics, dashboards) | `client.Single().WithTimestampBound(spanner.ExactStaleness(...))` | Served from local/read-only replicas without leader round-trip or lock contention. |

### Non-Negotiable Rules (Always Enforce)

1. **No monotonic primary keys or unguarded timestamp leading keys.** Never use auto-incrementing integers, raw timestamps, or UUIDv1/UUIDv7 as the leading column of a primary key or secondary index — they create write hotspots. Use UUIDv4, hashed prefixes, composite keys starting with a high-cardinality entity ID, or `BIT_REVERSED_POSITIVE` sequences.
2. **Keep `ReadWriteTransaction` closures short, pure, and retry-safe.** Spanner retries the closure on `Aborted`. Never perform external RPCs, HTTP calls, pub/sub publishes, or non-idempotent in-memory mutations inside the closure.
3. **Always release iterators and read-only transactions.** Call `defer iter.Stop()` (or use `iter.Do(...)`) on every `*spanner.RowIterator`, and `defer ro.Close()` on every `*spanner.ReadOnlyTransaction`.
4. **Always parameterize SQL queries.** Use `spanner.Statement{SQL: ..., Params: ...}` and `UNNEST(@ids)` for list filters. Never `fmt.Sprintf` values into SQL — it breaks query plan caching and risks SQL injection.
5. **Never `SELECT *`.** Always list columns explicitly so schema changes do not break `ToStruct`, index-only scans remain possible, and unnecessary bytes are not transferred.
6. **One `spanner.Client` per database.** Initialize once at startup, share across goroutines, and `defer client.Close()` on shutdown. Never create a client per request.
7. **Zero-downtime DDL only.** Use expand-and-contract for breaking schema changes (column renames, type changes, adding `NOT NULL`, dropping columns/indexes). Never couple a destructive DDL change with the code deploy that still reads/writes the old schema.
8. **Weigh the distributed cost of Foreign Keys and Secondary Indexes.** Unlike single-node databases (Postgres/MySQL), Spanner FKs and secondary indexes span distributed splits, add write amplification and lock checks, and consume mutation-limit budget. Prefer primary-key design and `INTERLEAVE IN PARENT` where they fit, and add enforced FKs or secondary indexes only when justified by a concrete query or integrity requirement.

## Workflow: Writing Spanner Go Code

1. **Schema & keys first**: Before writing Go code, check the DDL for key distribution (no hotspots), whether interleaving fits, and whether the primary key already serves the access pattern before adding secondary indexes. Consult [schema-and-migrations.md](./references/schema-and-migrations.md).
2. **Pick the lightest transaction mode**: Default to `Single()` (with staleness if acceptable) for reads, `Apply()` for blind writes, and `ReadWriteTransaction` only when atomicity or read-modify-write is required. Consult [transactions-and-writes.md](./references/transactions-and-writes.md).
3. **Write idiomatic Go client code**: Parameterize queries, use `UNNEST(@param)` for batch lookups instead of N+1 loops, check `iterator.Done`, handle `codes.NotFound` / `codes.AlreadyExists` via `spanner.ErrCode(err)`, and respect context deadlines. Consult [queries-and-go-client.md](./references/queries-and-go-client.md).
4. **Verify**:
   - Run unit/integration tests against the Spanner Emulator (`SPANNER_EMULATOR_HOST`).
   - Remember that the Emulator does **not** catch lock contention, real abort rates, or full-table-scan latency — inspect the query plan (`AnalyzeQuery` / Query Insights) for non-trivial queries.
   - Run `go test ./...` and `go vet ./...`.

## Workflow: Reviewing Spanner Code Changes

When asked to review a PR, commit, or diff touching Spanner Go code or DDL:

1. Load [review-checklist.md](./references/review-checklist.md) and scan the diff against every **Critical** and **High** check.
2. Load the relevant deep-dive reference if the diff includes DDL/migrations, complex RW transactions, or new queries.
3. Report findings grouped by severity (**Critical**, **High**, **Medium**), citing exact file paths and line numbers, explaining *why* it hurts Spanner in production (hotspotting, lock contention, retry bugs, full scans, downtime), and providing a concrete fix.
