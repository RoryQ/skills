# BigQuery Go Code Review Checklist

Use this checklist when reviewing PRs, commits, or diffs that touch `cloud.google.com/go/bigquery`, `bigquery/storage/managedwriter`, `bigquery/storage/apiv1`, or BigQuery GoogleSQL / DDL.

## Severity Levels

- **Critical (Must Fix)**: Runaway query cost, SQL injection, data loss/corruption, quota exhaustion, or client/stream leaks.
- **High (Performance & Cost)**: Missing partition pruning, `SELECT *`, single-row DML loops, legacy streaming inserts, or missing cost guardrails.
- **Medium (Maintainability & Hygiene)**: Missing labels, suboptimal joins/clustering, schema evolution hygiene, or test gaps.

---

## Critical Checks

- [ ] **Unparameterized SQL**: Are values interpolated via `fmt.Sprintf` or string concatenation instead of `bigquery.QueryParameter`?
- [ ] **Unbounded full-table scan on large tables**: Does a query omit a partition filter or wrap the partition column in a function (`WHERE DATE(ts) = ...`), risking terabyte-scale scans?
- [ ] **Missing `MaxBytesBilled` on dynamic / API-triggered queries**: Can user input or a bug trigger an uncapped on-demand scan?
- [ ] **Single-row DML in a loop**: Is code executing `INSERT`/`UPDATE`/`DELETE` statements one row at a time inside a `for` loop instead of using `managedwriter`, GCS Load Jobs, or set-based `MERGE`?
- [ ] **Client or `ManagedStream` created per request**: Is `bigquery.NewClient`, `managedwriter.NewClient`, or `NewManagedStream` called inside a handler or per-batch loop (leaking connections / exhausting stream quotas)?
- [ ] **Destructive `WriteTruncate` or `CREATE OR REPLACE TABLE` without safeguard**: Could a retry or partial failure wipe production data? Is `JobID` deterministic for idempotent load/DML retries?
- [ ] **Unchecked `AppendResult` errors**: Does `managedwriter` fire `AppendRows` without awaiting/checking `res.GetResult(ctx)` (silently dropping failed batches)?

## High Checks

- [ ] **`SELECT *` usage**: Does any query use `SELECT *` instead of explicit column projection?
- [ ] **`LIMIT` used as a cost control**: Is `LIMIT` assumed to reduce scanned bytes instead of partitioning/clustering or `table.Read(ctx)` preview?
- [ ] **New large table missing partitioning / `require_partition_filter = true`**: Should a new event/fact table be partitioned by date/timestamp with `require_partition_filter = true` and clustered on hot filter/join keys?
- [ ] **Legacy `table.Inserter()` (`tabledata.insertAll`) in new code**: Should new streaming code use `bigquery/storage/managedwriter` instead?
- [ ] **Synchronous / unbatched `managedwriter` appends**: Is `AppendRows` called with 1 row at a time or blocking synchronously on every single call instead of batching and pipelining?
- [ ] **Unpruned `MERGE` / `UPDATE` / `DELETE`**: Does a DML statement omit a partition filter on the target table (scanning/rewriting the whole table and resetting 90-day long-term storage)?
- [ ] **Large result export via REST `RowIterator`**: Is code pulling millions of rows via `q.Read(ctx)` without `EnableStorageReadClient(ctx)` or the Storage Read API (`bigquery/storage/apiv1`)?
- [ ] **Cartesian / many-to-many join risk**: Are join keys verified unique on at least one side, with filters pushed before joins?
- [ ] **Nullability mismatch**: Is a `NULLABLE` BigQuery column scanned into a non-nullable Go type (`string`, `int64`, `time.Time`)?

## Medium Checks

- [ ] **Missing `QueryConfig.Labels`**: Are programmatic queries tagged with low-cardinality `Labels` (`service`, `query`) for cost/slot attribution?
- [ ] **Cache-busting non-deterministic functions**: Does a frequently repeated query call `CURRENT_TIMESTAMP()` or `RAND()` when a bucketed `@asOf` parameter would allow free cache hits?
- [ ] **Exact `COUNT(DISTINCT)` on huge cardinality**: Could `APPROX_COUNT_DISTINCT` save substantial slots?
- [ ] **Intermediate `ORDER BY`**: Are CTEs/subqueries sorting unnecessarily before the outermost query?
- [ ] **Unnecessary normalization vs. `STRUCT`/`ARRAY`**: Would nested/repeated fields eliminate an expensive repeated join on tightly coupled 1-to-many data?

## Feature-Specific Checks (When Applicable)

### Materialized Views & BigLake / Iceberg
- [ ] **Base table change with active MV**: Is a base table dropped/restructured without dropping or updating dependent materialized views first?
- [ ] **Out-of-band GCS writes to Iceberg tables**: Does any code modify/delete Parquet files directly in a BigLake Iceberg GCS bucket outside BigQuery DDL/DML?

### Search, Vector Search & BQML
- [ ] **Post-filtering vs. pre-filtering in `VECTOR_SEARCH`**: Are selective filters applied as pre-filters on indexed columns rather than post-filters that reduce recall?
- [ ] **Uncapped `AI.PREDICT` / `ML.GENERATE_EMBEDDING` batch size**: Are model/LLM calls bounded and cost-checked before running over large tables?

---

## Review Output Format

Structure BigQuery code reviews concisely:

```markdown
### Summary
<1-2 sentence overview of the change and overall cost/performance risk>

### Findings

#### Critical
- **`path/to/file.go:42`** — <Issue title>: <Why this causes cost spikes, quota errors, or bugs in BigQuery>. **Fix**: <Concrete code or SQL change>.

#### High
- ...

#### Medium
- ...

### Verified / Looks Good
- <Brief note on good BigQuery practices observed, e.g. sargable partition filter, MaxBytesBilled set, batched managedwriter>
```

If there are no findings in a severity tier, omit that tier.
