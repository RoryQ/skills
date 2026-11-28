---
name: bigquery-go
description: >-
  Best practices for writing and reviewing Google Cloud BigQuery code in Go
  (`cloud.google.com/go/bigquery`, `bigquery/storage/managedwriter`,
  `bigquery/storage/apiv1`) with GoogleSQL, schema/partitioning/clustering DDL,
  Storage Write/Read APIs, and cost optimization. Use when designing BigQuery
  tables, writing or optimizing BigQuery SQL or Go client code, ingesting data
  via Storage Write API or load jobs, or reviewing PRs and diffs that touch
  BigQuery Go code or SQL/DDL. Not for Cloud Spanner (use spanner-go), OLTP
  databases, or general Go style unrelated to BigQuery.
---

# Google Cloud BigQuery (Go + GoogleSQL) Best Practices

Use this skill when **writing** or **reviewing** Go code using `cloud.google.com/go/bigquery`, `bigquery/storage/managedwriter`, `bigquery/storage/apiv1`, or BigQuery GoogleSQL / DDL.

## Reference Guides (Load On Demand)

Read only the reference files relevant to the task at hand. **Keep designs minimal**: do not introduce optional features (Materialized Views, BigLake/Iceberg, Search/Vector indexes, BQML) unless the task explicitly calls for them or the codebase already uses them.

### Core Guides
- **Schema design, partitioning, clustering, `STRUCT`/`ARRAY` & storage billing**: [schema-and-storage.md](./references/schema-and-storage.md)
- **Query performance, cost control, partition pruning, joins & DML**: [queries-and-cost.md](./references/queries-and-cost.md)
- **Ingestion (Storage Write API vs Load Jobs) & Go client patterns**: [ingestion-and-go-client.md](./references/ingestion-and-go-client.md)
- **PR & diff review checklist, red flags & review output format**: [review-checklist.md](./references/review-checklist.md)
- **Canonical Google doc URLs & update metadata (for citations/refresh — do not fetch at runtime)**: [sources.md](./references/sources.md)

### Optional Feature Guides (Load Only If Task/PR Uses These Features)
- **Materialized Views & BigLake / Apache Iceberg**: [materialized-views-and-biglake.md](./references/materialized-views-and-biglake.md)
- **Search Indexes, Vector Search & BQML / AI Functions**: [search-vector-and-bqml.md](./references/search-vector-and-bqml.md)

## Quick Decision Table: Ingestion & Reading

| Need | Use | Why |
| :--- | :--- | :--- |
| Bulk batch ingestion from files (hourly/daily ETL) | GCS Load Job (`table.LoaderFrom(gcsRef)`) with Parquet/Avro | Free compute for load jobs; columnar/binary formats load faster and cheaper than CSV/JSON. |
| Continuous / high-throughput streaming from Go | Storage Write API (`bigquery/storage/managedwriter`) | Lower cost, higher throughput, schema validation, and no legacy streaming-buffer DML penalties. |
| Exactly-once / transactional batch writes | Storage Write API (`PendingStream` or `BufferedStream`) | Atomic multi-batch commit (`BatchCommitWriteStreams`) or offset-based deduplication. |
| Legacy `table.Inserter()` (`tabledata.insertAll`) | **Avoid for new code** | Higher cost, best-effort dedupe, and streaming buffer delays exports/table copies. |
| Normal query results (small/medium) | `q := client.Query(sql); iter, err := q.Read(ctx)` | Simple and idiomatic; always set `MaxBytesBilled` and `Labels`. |
| Exporting / reading millions of rows in Go | Storage Read API (`bigquery/storage/apiv1`) | Parallel gRPC streams (Arrow/Avro) with column/row projection; avoids slow REST pagination. |

## Non-Negotiable Rules (Always Enforce)

1. **Never `SELECT *`.** BigQuery is columnar and bills/scans per referenced column. Always project only the columns you need.
2. **Never rely on `LIMIT` to save cost.** `LIMIT` restricts returned rows, **not** bytes scanned. Use partition filters, clustering filters, or table preview APIs (`table.Read(ctx)`) instead.
3. **Preserve partition pruning.** Filter directly on the raw partition column (`ts >= @start AND ts < @end`), never wrapped in a function (`DATE(ts) = ...`). Set `require_partition_filter = true` on large partitioned tables.
4. **Always parameterize SQL.** Use `bigquery.QueryParameter` (`@param`) — never `fmt.Sprintf` values into SQL.
5. **Set cost guardrails and labels.** Set `QueryConfig.MaxBytesBilled` on programmatic queries (use `DryRun: true` to estimate dynamic queries) and attach low-cardinality `Labels` for billing/job attribution.
6. **Batch writes; never run single-row DML in loops.** BigQuery is an analytical warehouse, not an OLTP store. Batch with `managedwriter` (1,000–10,000 rows per `AppendRows`), GCS Load Jobs, or set-based `MERGE` statements.
7. **Reuse clients across goroutines.** Create one `*bigquery.Client` and one `*managedwriter.Client` per process at startup and `defer Close()` on shutdown. Never create clients or write streams per request.
8. **Use BigQuery for analytics, not OLTP.** If a workload needs sub-second point lookups or high-frequency row-level updates, it belongs in Spanner/Cloud SQL, not BigQuery.

## Workflow: Writing BigQuery Go Code

1. **Schema & layout first**: Check whether tables are partitioned (and have `require_partition_filter = true`), clustered on hot filter/join keys, and using `STRUCT`/`ARRAY` where denormalization avoids expensive joins. Consult [schema-and-storage.md](./references/schema-and-storage.md).
2. **Optimize SQL & cap cost**: Select explicit columns, keep partition predicates sargable, set `MaxBytesBilled` and `Labels`, and validate query plans / bytes processed with `DryRun`. Consult [queries-and-cost.md](./references/queries-and-cost.md).
3. **Use the right Go ingestion/read API**: Prefer `managedwriter` (pipelined async `AppendRows` in batches) or GCS Load Jobs for writes, and Storage Read API for large table scans. Consult [ingestion-and-go-client.md](./references/ingestion-and-go-client.md).
4. **Verify**: Run `go test ./...` and `go vet ./...`; validate non-trivial SQL with BigQuery `DryRun` (or `bq query --dry_run`) to confirm partition pruning and bytes processed.

## Workflow: Reviewing BigQuery Code Changes

When reviewing a PR, commit, or diff touching BigQuery Go code or SQL/DDL:

1. Load [review-checklist.md](./references/review-checklist.md) and check the diff against every **Critical** and **High** item.
2. Load the relevant deep-dive reference for DDL/schema changes, complex SQL, or Storage Write/Read API code.
3. Report findings grouped by severity (**Critical**, **High**, **Medium**), citing exact file paths and line numbers, explaining the cost/performance/correctness impact in BigQuery, and giving a concrete fix.
