# Go Client Patterns, Queries, Types & Emulator Testing

## 1. Client Lifecycle & Sessions

- **Create one `*spanner.Client` per database** at process startup, inject it into repositories/handlers, and `defer client.Close()` on shutdown. It is safe for concurrent use across goroutines.
- **Never create a `spanner.Client` per HTTP/gRPC request**: Each client opens gRPC channels and session pools, causing severe latency, memory leaks, and session exhaustion.
- **Multiplexed sessions**: Modern `cloud.google.com/go/spanner` uses multiplexed sessions by default, which dramatically reduces the need for manual `SessionPoolConfig` tuning. Avoid overriding `MinOpened`/`MaxOpened` unless profiling shows a specific bottleneck on an older client version.
- **Always pass request-scoped `ctx` with a deadline** into every Spanner call so slow or stuck queries do not leak goroutines or hold locks indefinitely.

## 1b. Observability & Workload Isolation (`RequestTag`, `TransactionTag`, `Priority`)

Always tag hot queries/transactions and lower priority on background workloads:

```go
// Tag and deprioritize a background query
iter := client.Single().QueryWithOptions(ctx, stmt, spanner.QueryOptions{
    RequestTag: "billing_nightly_reconcile",
    Priority:   sppb.RequestOptions_PRIORITY_LOW,
})
defer iter.Stop()
```

- **`RequestTag` / `TransactionTag`**: Surfaces directly in Query Insights, Lock Insights, and `SPANNER_SYS.QUERY_STATS` / `TXN_STATS` / `LOCK_STATS`, letting you trace CPU spikes and lock contention to an exact Go handler or job. Keep tag cardinality low (use operation names, never user IDs or timestamps).
- **`Priority`**: Set `PRIORITY_LOW` on batch jobs, backfills, and analytics queries so Spanner prioritizes foreground OLTP traffic during CPU pressure.

## 2. `RowIterator` Discipline

Every `*spanner.RowIterator` holds an underlying gRPC stream. Failing to stop it leaks streams and connections.

### Preferred Pattern: `iter.Do` (auto-stops on return)
```go
var users []User
err := client.Single().Query(ctx, stmt).Do(func(r *spanner.Row) error {
    var u User
    if err := r.ToStruct(&u); err != nil {
        return err
    }
    users = append(users, u)
    return nil
})
```

### Manual Iteration: Always `defer iter.Stop()`
```go
iter := client.Single().Query(ctx, stmt)
defer iter.Stop()

for {
    row, err := iter.Next()
    if errors.Is(err, iterator.Done) {
        break
    }
    if err != nil {
        return fmt.Errorf("iterate users: %w", err)
    }
    // process row
}
```
- Never ignore `iter.Stop()`, even on early `return` or `break`.
- Always check `errors.Is(err, iterator.Done)` (from `google.golang.org/api/iterator`), not `io.EOF`.

## 3. Query Best Practices

### Always Use Query Parameters
Query parameterization protects against SQL injection **and** lets Spanner cache compiled query execution plans (skipping repeated parsing/optimization).

```go
// GOOD: Parameterized with UNNEST for list filters
stmt := spanner.Statement{
    SQL: `SELECT OrderId, Status, TotalCents
          FROM Orders
          WHERE CustomerId = @customerID
            AND OrderId IN UNNEST(@orderIDs)`,
    Params: map[string]any{
        "customerID": customerID,
        "orderIDs":   orderIDs, // []string
    },
}
```

**Anti-patterns to avoid:**
- `fmt.Sprintf("SELECT ... WHERE id = '%s'", id)` — SQL injection + destroys plan cache.
- Dynamically building `WHERE id IN (@id0, @id1, ...)` with varying lengths — creates a separate cached plan per slice length. Use `WHERE id IN UNNEST(@ids)` instead.
- N+1 queries in a loop — batch with `IN UNNEST(@ids)` or `client.Single().Read(ctx, table, spanner.KeySets(...), cols)`.

### Never `SELECT *`
- Explicit column lists allow **index-only scans** (when covered by `STORING`), transfer less data, and prevent `row.ToStruct(&dst)` from failing when a new column is added to the table.
- If you must tolerate extra columns during a migration, `row.ToStructLenient(&dst)` exists, but explicit column lists are still preferred.

### Pagination: Use Keyset Pagination, Not `OFFSET`
`LIMIT N OFFSET M` scans and discards `M` rows on every page, degrading linearly with depth.

```sql
-- GOOD: Keyset pagination
SELECT OrderId, CreatedAt, TotalCents
FROM Orders
WHERE CustomerId = @customerID
  AND (CreatedAt < @lastCreatedAt
       OR (CreatedAt = @lastCreatedAt AND OrderId > @lastOrderID))
ORDER BY CreatedAt DESC, OrderId ASC
LIMIT @pageSize
```

### Struct Scanning & Tags
Use `spanner:"ColumnName"` tags on structs used with `ToStruct` / `InsertStruct` / `UpdateStruct` / `InsertOrUpdateStruct`:

```go
type Order struct {
    OrderID    string             `spanner:"OrderId"`
    CustomerID string             `spanner:"CustomerId"`
    Notes      spanner.NullString `spanner:"Notes"`
    UpdatedAt  time.Time          `spanner:"UpdatedAt"`
}
```

### Analytical Queries (HTAP / Columnar Engine & Approximate Aggregates)
- For analytical aggregations (`COUNT(DISTINCT ...)`, percentiles) over large datasets, prefer **approximate aggregate functions** (`APPROX_COUNT_DISTINCT`, etc.) when exact precision isn't required.
- Combine **stale reads (`ExactStaleness`)**, **`DirectedReadOptions`** (targeting read-only replicas), and **`PRIORITY_LOW`** so analytical scans (and Spanner's columnar engine, when enabled) never compete with OLTP writes.

## 4. Go Types, Nullability & Commit Timestamps

| GoogleSQL Type | Non-Null Go Type | Nullable Go Type |
| :--- | :--- | :--- |
| `STRING` | `string` | `spanner.NullString` (or `*string`) |
| `INT64` | `int64` | `spanner.NullInt64` (or `*int64`) |
| `FLOAT64` | `float64` | `spanner.NullFloat64` (or `*float64`) |
| `BOOL` | `bool` | `spanner.NullBool` (or `*bool`) |
| `BYTES` | `[]byte` | `[]byte` (`nil` is `NULL`) |
| `TIMESTAMP` | `time.Time` | `spanner.NullTime` (or `*time.Time`) |
| `DATE` | `civil.Date` (`cloud.google.com/go/civil`) | `spanner.NullDate` (or `*civil.Date`) |
| `NUMERIC` | `big.Rat` | `spanner.NullNumeric` (or `*big.Rat`) |
| `JSON` | `spanner.NullJSON` | `spanner.NullJSON` |

- **Scanning a `NULL` column into a non-nullable Go type** (e.g., `string`, `int64`) returns a runtime error. Match Go nullability to the DDL's `NOT NULL` constraints.
- **Commit timestamps**:
  - Column must have `OPTIONS (allow_commit_timestamp = true)`.
  - In mutations, pass `spanner.CommitTimestamp`. In DML, use `PENDING_COMMIT_TIMESTAMP()`.
  - **Gotcha**: Once a transaction writes `PENDING_COMMIT_TIMESTAMP()` to a column, you cannot read that column again in the same transaction.

## 5. Error Handling

Use `spanner.ErrCode(err)` (which returns `codes.Code` from `google.golang.org/grpc/codes`):

```go
row, err := client.Single().ReadRow(ctx, "Users", spanner.Key{id}, cols)
if spanner.ErrCode(err) == codes.NotFound {
    return nil, ErrUserNotFound
}
if err != nil {
    return nil, fmt.Errorf("read user %s: %w", id, err)
}
```

- `codes.NotFound`: Row doesn't exist (from `ReadRow` or `Update` mutation on missing row).
- `codes.AlreadyExists`: Duplicate primary key or unique index violation (e.g., `Insert` mutation).
- `codes.Aborted`: Handled automatically inside `ReadWriteTransaction`; if you see it returned from `ReadWriteTransaction`, it usually means the context deadline expired while retrying under heavy contention, or the closure masked the error.
- `codes.DeadlineExceeded` / `codes.Canceled`: Context timed out or caller canceled.
- Always wrap errors with `%w` so callers (and Spanner's retry loop!) can inspect underlying gRPC status codes.

## 6. Testing with the Spanner Emulator

Set `SPANNER_EMULATOR_HOST=localhost:9010` (the Go client automatically connects to the emulator with insecure credentials — no GCP auth needed).

### Recommended Test Setup
- **Isolate tests**: Create a unique database (or instance + database) per test package/case, or clean tables between tests, so parallel tests (`t.Parallel()`) don't collide.
- **Load real DDL files**: Apply the exact production `.sql` DDL migrations to the emulator database during test setup so schema drift is caught immediately.
- **Use `spanner.NewClientWithConfig`** with minimal setup; always `t.Cleanup(client.Close)`.

### Known Emulator Limitations (Do Not Rely on Emulator Alone For These)
1. **Single-transaction execution**: The emulator executes read-write transactions serially (one at a time). It **cannot** reproduce real lock contention, deadlocks, or `Aborted` retry behavior — test retry idempotency explicitly (e.g., by invoking the closure twice or injecting a synthetic `codes.Aborted` in unit tests).
2. **No realistic performance or query plans**: Full table scans over 100 rows feel instant on the emulator. Always verify indexes and query plans (`AnalyzeQuery` / Spanner Studio / Query Insights) on realistic data.
3. **Behavioral gaps**: Some features behave differently or are unsupported in the emulator (e.g., TTL background deletion, certain `SPANNER_SYS` stats tables, split limits, and some newer GoogleSQL functions). Check emulator release notes when hitting unexpected errors.
