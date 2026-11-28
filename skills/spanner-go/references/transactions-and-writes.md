# Transactions, Stale Reads, Lock Contention & Writes

## 1. Transaction Types

### Single-Use Read (`client.Single()`)
Use for a single point read or query. No explicit `Close()` is required (still close the `RowIterator`!).

```go
row, err := client.Single().ReadRow(ctx, "Users", spanner.Key{userID}, []string{"Email", "DisplayName"})
```

### Multi-Use Read-Only Transaction (`client.ReadOnlyTransaction()`)
Use when you need **multiple reads** to see a consistent point-in-time snapshot without taking locks. **Always `defer ro.Close()`**.

```go
ro := client.ReadOnlyTransaction()
defer ro.Close()

// Both reads execute at the exact same Spanner timestamp.
iter1 := ro.Query(ctx, stmt1)
defer iter1.Stop()
// ...
iter2 := ro.Query(ctx, stmt2)
defer iter2.Stop()
// ...
```

### Read-Write Transaction (`client.ReadWriteTransaction()`)
Use for atomic read-modify-write operations or multi-statement writes.

```go
commitTS, err := client.ReadWriteTransaction(ctx, func(ctx context.Context, txn *spanner.ReadWriteTransaction) error {
    row, err := txn.ReadRow(ctx, "Accounts", spanner.Key{accountID}, []string{"Balance"})
    if err != nil {
        return err
    }
    var balance int64
    if err := row.Columns(&balance); err != nil {
        return err
    }
    if balance < amount {
        return ErrInsufficientFunds
    }
    return txn.BufferWrite([]*spanner.Mutation{
        spanner.Update("Accounts", []string{"AccountId", "Balance"}, []any{accountID, balance - amount}),
    })
})
```

#### Critical Retry-Safety Rules for `ReadWriteTransaction`
Spanner automatically retries the closure when a transaction is `Aborted` (e.g., lock conflict or transient failure). Therefore:
- **No external side effects inside the closure**: Never send emails, publish Pub/Sub messages, call external HTTP/gRPC APIs, or emit non-idempotent metrics inside `fn`. Perform side effects **after** `ReadWriteTransaction` returns `nil`, or use the transactional outbox pattern.
- **Reset local slices/maps/accumulators at the top of `fn`**: If the closure appends to an outer slice or mutates an outer struct, retries will duplicate entries or corrupt state.
- **Do not swallow `Aborted` errors**: Return Spanner errors directly (or wrap with `%w` so `spanner.ErrCode` / `errors.As` still detects `codes.Aborted`). Returning a custom error that hides `codes.Aborted` breaks automatic retries!
- **Keep closures fast**: Holding locks across slow work increases abort rates for all concurrent transactions touching those rows.

### Concurrency Control: `ReadLockMode` & `IsolationLevel`
By default, Spanner uses **Serializable** isolation with **pessimistic** locking (reads in RW transactions acquire shared locks). You can tune both via `ReadWriteTransactionWithOptions`:

```go
_, err := client.ReadWriteTransactionWithOptions(ctx, func(ctx context.Context, txn *spanner.ReadWriteTransaction) error {
    // ...
    return nil
}, spanner.TransactionOptions{
    ReadLockMode:   sppb.TransactionOptions_ReadWrite_OPTIMISTIC,
    IsolationLevel: sppb.TransactionOptions_REPEATABLE_READ,
    TransactionTag: "checkout_reserve_inventory",
})
```

- **`ReadLockMode`**: Use `OPTIMISTIC` for read-heavy, low-contention transactions (reads skip locks; commit validates no read rows changed and retries if they did). Keep `PESSIMISTIC` under high contention on the same rows to avoid commit-time abort storms.
- **`IsolationLevel`**: Keep `SERIALIZABLE` (default) when phantom reads or strict external serializability matter (e.g., financial ledgers, uniqueness checks). Use `REPEATABLE_READ` when you need higher throughput under read-write contention and can tolerate phantom rows.

## 2. Stale Reads & Directed Reads (Offloading Leader & Isolating Workloads)

Strong reads must contact the Paxos leader and can wait behind in-flight read-write locks. Whenever your use case tolerates slight staleness (e.g., 5–15 seconds for dashboards, caches, search results, background jobs, multi-region reads), use a **bounded stale read**:

```go
// Exact staleness (recommended for multi-region read replicas — avoids leader round-trip):
ro := client.Single().WithTimestampBound(spanner.ExactStaleness(15 * time.Second))

// Max staleness (only valid on single-use reads, NOT multi-use ReadOnlyTransaction):
ro := client.Single().WithTimestampBound(spanner.MaxStaleness(10 * time.Second))
```

- **Prefer `ExactStaleness(15 * time.Second)`** over `MaxStaleness` when you want predictable local-replica reads in multi-region instances or need a multi-use `ReadOnlyTransaction`.
- **Never use stale reads** when read-your-own-writes or strict linearizability is required (e.g., immediately after a user mutates their own record, or financial/auth checks).
- **Directed Reads (`DirectedReadOptions`)**: In multi-region instances, route stale/read-only queries to specific regions or read-only replicas (via `QueryOptions{DirectedReadOptions: ...}` or `ReadOptions{DirectedReadOptions: ...}`) to keep analytics/batch traffic off your primary OLTP replicas or pin reads to the nearest region.

## 3. Reducing Lock Contention & Aborts

1. **Read only the columns you need**: Spanner locks at the **row + column** granularity (lock-column groups). Reading unnecessary columns widens the lock footprint and causes avoidable conflicts.
2. **Acquire locks in a consistent order**: When updating multiple rows (e.g., transferring between two accounts `A` and `B`), sort the keys deterministically before reading/updating to prevent deadlocks.
3. **Move read-only lookups outside the RW transaction** if strict consistency with the write isn't required (e.g., fetching static config or user profile metadata).
4. **Use `Apply()` instead of `ReadWriteTransaction`** for blind writes (when you don't need to read before writing). For idempotent blind writes (like `InsertOrUpdate` or `Delete`), use `spanner.ApplyAtLeastOnce()` to skip replay-protection lock overhead:
   ```go
   _, err := client.Apply(ctx, muts, spanner.ApplyAtLeastOnce())
   ```
5. **Avoid hot counter rows**: Don't increment a single global counter row on every request. Shard counters across `N` rows and sum on read, or aggregate asynchronously.

## 4. DML vs. Mutations

| Feature | Mutations (`BufferWrite` / `Apply`) | DML (`txn.Update` / `txn.BatchUpdate`) |
| :--- | :--- | :--- |
| **Read-your-own-writes in same txn** | **No** — buffered until commit | **Yes** — subsequent queries in the same txn see prior DML changes |
| **Conditional / set-based updates** | No (must read keys first) | Yes (`UPDATE ... WHERE ...`, `DELETE ... WHERE ...`) |
| **Server-side expressions** | Only `spanner.CommitTimestamp` | Full SQL expressions (`Balance = Balance - @amt`) |
| **Blind single-RPC write** | Yes (`client.Apply`) | Requires `ReadWriteTransaction` |
| **Batching multiple writes** | Pass slice to `BufferWrite` / `Apply` | Use `txn.BatchUpdate(ctx, stmts)` (1 RPC instead of N) |

### Key Rules
- **Don't mix Mutations and DML carelessly**: If you buffer a mutation and then run a `txn.Query` in the same transaction, the query **will not** see the mutation. Use DML if you need read-your-own-writes.
- **Use `txn.BatchUpdate` for multiple DML statements**: Sending N separate `txn.Update` calls adds N round-trips while holding locks. `BatchUpdate` pipelines them in a single RPC.
- **Mind the transaction mutation limit**: Spanner caps a single RW transaction at **80,000 mutations** (including secondary index entries and `ON DELETE CASCADE` children!) and **100 MB** of data. Keep batches well below this (e.g., 500–2,000 rows per transaction).

## 5. Bulk Operations: `BatchWrite` & Partitioned DML (`PartitionedUpdate`)

### High-Throughput Bulk Ingestion (`client.BatchWrite`)
Use `client.BatchWrite(ctx, mutationGroups)` when ingesting many independent batches of mutations (e.g., event ingestion, ETL loaders):

```go
iter := client.BatchWrite(ctx, mutationGroups) // []*spanner.MutationGroup
err := iter.Do(func(r *sppb.BatchWriteResponse) error {
    if r.Status.Code != int32(codes.OK) {
        // Handle per-group failure (r.Indexes lists which groups this response covers)
        return handlePartialFailure(r.Indexes, r.Status)
    }
    return nil
})
```

- **Atomicity scope**: Mutations *within* a single `MutationGroup` commit atomically; *different* groups commit independently in unspecified order.
- **Partial failures**: Always inspect `r.Status` and `r.Indexes` for every response — some groups can succeed while others fail.
- **Must be idempotent**: `BatchWrite` is **not** replay-protected; use idempotent mutations (`InsertOrUpdate`, `Delete`) and avoid non-idempotent blind inserts without duplicate handling.

### Bulk Set-Based Updates (`client.PartitionedUpdate`)
For large SQL backfills or bulk deletes that exceed normal transaction limits:

```go
rowCount, err := client.PartitionedUpdate(ctx, spanner.Statement{
    SQL: "UPDATE Users SET Status = 'INACTIVE' WHERE LastLoginAt < @cutoff AND Status != 'INACTIVE'",
    Params: map[string]any{"cutoff": cutoff},
})
```

- **Must be idempotent**: PDML executes independently per partition with **at-least-once** semantics. Always write a `WHERE` clause that makes re-execution a no-op (e.g., `AND Status != 'INACTIVE'`).
- **Not atomic across the table**: Concurrent readers can observe partial progress while PDML runs.
- **Cannot use complex SQL**: No `ORDER BY`, `LIMIT`, joins across non-interleaved tables, or subqueries in some positions. For complex backfills, page through the table by primary key and run small, throttled `ReadWriteTransaction` batches instead.
