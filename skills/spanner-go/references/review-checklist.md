# Spanner Go Code Review Checklist

Use this checklist when reviewing PRs, commits, or diffs that touch `cloud.google.com/go/spanner` code, GoogleSQL queries, or Spanner DDL migrations.

## Severity Levels

- **Critical (Must Fix)**: Production outage risk, data corruption, hotspotting, resource leaks, SQL injection, or broken retries.
- **High (Performance & Reliability)**: Lock contention, full table scans, N+1 queries, mutation limit risk, or missing error handling.
- **Medium (Maintainability & Hygiene)**: Code clarity, test coverage, emulator caveats, or minor inefficiencies.

---

## Critical Checks

- [ ] **Hotspotting primary keys or secondary indexes**: Is a new table or index using an auto-incrementing integer, raw `TIMESTAMP`, or time-ordered UUID (UUIDv1/v7/ULID) as the leading key column?
- [ ] **Non-idempotent `ReadWriteTransaction` closure**: Does the closure call external APIs/RPCs, publish messages, mutate outer slices/maps without resetting, or swallow `codes.Aborted` errors?
- [ ] **Leaked `RowIterator` or `ReadOnlyTransaction`**: Is any `Query`/`Read` missing `defer iter.Stop()` (or `.Do(...)`), or any `ReadOnlyTransaction()` missing `defer ro.Close()`?
- [ ] **Client created per request**: Is `spanner.NewClient` called inside a handler, helper, or loop instead of once at startup?
- [ ] **Unparameterized SQL**: Are values interpolated into SQL via `fmt.Sprintf` / string concatenation instead of `spanner.Statement.Params`?
- [ ] **Unsafe / breaking DDL**: Does a single migration drop a column/index still used by running code, add a `NOT NULL` column to an existing table without expand-and-contract, or attempt to alter a primary key?
- [ ] **Read-your-own-writes bug with `BufferWrite`**: Does a `ReadWriteTransaction` call `txn.BufferWrite(...)` and then expect a subsequent `txn.Read`/`txn.Query` in the same transaction to see those changes? (Must use DML instead.)

## High Checks

- [ ] **Unnecessary `ReadWriteTransaction`**: Is a read-only operation using `ReadWriteTransaction` (acquiring locks), or is a blind write using `ReadWriteTransaction` instead of `client.Apply`?
- [ ] **Missing stale read opportunity**: Are read-heavy, staleness-tolerant queries (dashboards, feeds, analytics, background jobs) using strong reads instead of `ExactStaleness`?
- [ ] **Lock contention inside RW transactions**: Are slow operations, unrelated reads, or wide `SELECT`s happening inside a `ReadWriteTransaction`? Are multi-row updates lacking deterministic key ordering?
- [ ] **Unjustified Foreign Keys**: Does the PR add an enforced `FOREIGN KEY` where `INTERLEAVE IN PARENT` or application-level integrity / `NOT ENFORCED` would avoid cross-split lock checks and hidden backing indexes? Does it also add a redundant manual index on the same FK columns?
- [ ] **Speculative or excessive secondary indexes**: Is every new `CREATE INDEX` backed by a concrete, hot query that cannot use the primary key? Does the table already have many indexes adding write amplification and mutation-limit pressure?
- [ ] **Missing index / full table scan**: Does a new hot `WHERE` or `ORDER BY` clause lack a supporting primary key prefix or secondary index? Should hot queries have a `STORING` clause for index-only scans?
- [ ] **N+1 queries or dynamic `IN (...)` clauses**: Is code querying Spanner inside a `for` loop instead of batching with `UNNEST(@ids)` or `KeySets`? Is it sending multiple `txn.Update` calls instead of `txn.BatchUpdate`?
- [ ] **Mutation limit risk**: Can a single transaction (including secondary indexes and `ON DELETE CASCADE` children) exceed 80,000 mutations or 100 MB? Should a bulk update use `PartitionedUpdate` (with idempotent `WHERE`) or chunked batches?
- [ ] **`SELECT *` usage**: Does any query use `SELECT *`, risking breakage on column additions and preventing index-only scans?
- [ ] **`OFFSET` pagination**: Is deep pagination using `OFFSET` instead of keyset pagination?
- [ ] **Nullability mismatch**: Is a nullable DDL column scanned into a non-nullable Go type (e.g., `string`, `int64`)?
- [ ] **TTL queries not filtering expired rows**: If a table relies on `ROW DELETION POLICY`, do application queries still filter out expired rows (since TTL deletion is asynchronous)?

## Medium Checks

- [ ] **Context deadlines & error wrapping**: Do Spanner calls propagate request `ctx`? Are errors wrapped with `%w` and checked via `spanner.ErrCode(err)` (`codes.NotFound`, `codes.AlreadyExists`) rather than string matching?
- [ ] **Interleaving trade-offs**: Should a tightly coupled child table be interleaved in its parent? Conversely, could an interleaved child table grow unboundedly under one parent?
- [ ] **`FORCE_INDEX` hints**: If present, is there a documented justification?
- [ ] **Emulator test gaps**: Do tests apply real DDL migrations, isolate database state, and avoid assuming the emulator validates concurrency/aborts or query performance?
- [ ] **Missing tags / priority on hot or background paths**: Do critical queries/transactions set low-cardinality `RequestTag`/`TransactionTag` for Query Insights, and do background jobs set `PRIORITY_LOW` (and `DirectedReadOptions` where appropriate)?
- [ ] **`BatchWrite` partial failures & idempotency**: Does any `client.BatchWrite` call check `r.Status` / `r.Indexes` for every response and use idempotent mutations?
- [ ] **Proto Bundle hygiene**: Are proto bundles kept < 500 KiB, with all nested message types declared in `CREATE PROTO BUNDLE` and no lossy `PROTO -> STRING -> PROTO` casts?

## Feature-Specific Checks (When Applicable)

### Spanner Queues
- [ ] **Large queue payloads**: Are payloads kept small (< 4 KB) with large blobs stored out-of-band?
- [ ] **Missing `ASSERT_ROWS_MODIFIED 1` on ack**: Does `DELETE FROM <Queue>` use `ASSERT_ROWS_MODIFIED 1` inside the result `ReadWriteTransaction` to prevent duplicate commits after lease expiry?
- [ ] **Missing lease renewal / slow work in txn**: Do long-running consumers renew leases with `RENEWLEASE_<QueueName>` outside any RW transaction, and handle empty/`NULL` `SpannerNewLeaseToken`?
- [ ] **Non-idempotent consumer**: Are external side effects guarded against at-least-once redelivery?

### Spanner Graph (GQL)
- [ ] **Unbounded variable-length traversals**: Are path quantifiers bounded (e.g., `-{1,3}->`) and anchored on selective keys/labels?
- [ ] **Missing reverse-traversal index or supernode interleaving**: Do incoming edge traversals have a supporting secondary index, and are high-fanout "supernode" edge tables kept un-interleaved?
- [ ] **Graph DDL ordering**: Are property graph references updated via `CREATE OR REPLACE PROPERTY GRAPH` before dropping underlying columns/tables?

### Change Streams
- [ ] **Over-broad `FOR ALL` or heavy `value_capture_type`**: Does the change stream watch only required tables/columns with the lightest capture mode needed?
- [ ] **Missing `exclude_ttl_deletes = true`**: On tables with `ROW DELETION POLICY`, are TTL deletes excluded unless intentionally consumed?
- [ ] **Custom consumer gaps**: If reading `READ_<StreamName>` in Go instead of Dataflow, does it handle `child_partitions_record`, checkpoint `heartbeat_record`, and process records idempotently?

### Full-Text & Vector Search
- [ ] **Missing `IS NOT NULL` on vector column**: Does every ANN vector search query include `WHERE <EmbeddingCol> IS NOT NULL` and match the index's `distance_type`?
- [ ] **Client-side hybrid merge**: Are FTS + vector searches merged in Go instead of using server-side hybrid/fusion SQL?
- [ ] **Non-hidden `TOKENLIST` columns**: Are generated `TOKENLIST` columns marked `HIDDEN`?

---

## Review Output Format

Structure Spanner code reviews concisely:

```markdown
### Summary
<1-2 sentence overview of the change and overall risk>

### Findings

#### Critical
- **`path/to/file.go:42`** — <Issue title>: <Why this causes problems in Spanner>. **Fix**: <Concrete code or DDL change>.

#### High
- ...

#### Medium
- ...

### Verified / Looks Good
- <Brief note on good Spanner practices observed, e.g. parameterized UNNEST, proper defer iter.Stop()>
```

If there are no findings in a severity tier, omit that tier.
