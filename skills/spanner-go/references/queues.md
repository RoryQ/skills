# Spanner Queues (Native Transactional Messaging)

Spanner queues embed transactional messaging directly inside your Spanner database, letting you atomically update state and enqueue/acknowledge messages in the same `ReadWriteTransaction`.

## 1. Queue DDL

Define a queue with `CREATE QUEUE`. Spanner automatically manages the `DeliverTime` system column (supporting immediate or scheduled future delivery).

```sql
CREATE QUEUE OrderTasks (
  OrderId STRING(36) NOT NULL,
  TaskId STRING(36) NOT NULL,
  Payload BYTES(MAX) NOT NULL,
) PRIMARY KEY (OrderId, TaskId);
```

- Follow the same **primary key distribution** rules as regular tables (no monotonic leading keys).
- Optionally use `INTERLEAVE IN PARENT` when tasks are tightly coupled to a parent entity for co-location.

## 2. Enqueue (Transactional `INSERT`)

Enqueue messages in the **same `ReadWriteTransaction`** as your business state mutation so both commit or roll back atomically:

```go
_, err := client.ReadWriteTransaction(ctx, func(ctx context.Context, txn *spanner.ReadWriteTransaction) error {
    // 1. Update business state
    if _, err := txn.Update(ctx, spanner.Statement{
        SQL:    "UPDATE Orders SET Status = 'QUEUED' WHERE OrderId = @orderId",
        Params: map[string]any{"orderId": orderID},
    }); err != nil {
        return err
    }
    // 2. Atomically enqueue task (optionally set DeliverTime for delayed execution)
    _, err := txn.Update(ctx, spanner.Statement{
        SQL:    "INSERT INTO OrderTasks (OrderId, TaskId, Payload) VALUES (@orderId, @taskId, @payload)",
        Params: map[string]any{"orderId": orderID, "taskId": taskID, "payload": payload},
    })
    return err
})
```

## 3. Receive & Lease Management

Workers pull leased messages using the system-generated streaming TVF `RECEIVE_<QueueName>(...)`:

```sql
SELECT OrderId, TaskId, Payload, DeliverTime, SpannerLeaseToken, SpannerLeaseExpirationTimestamp
FROM RECEIVE_OrderTasks(max_duration => '20m', max_batch_size => 50);
```

- **Default lease is ~10 seconds**: If processing takes longer, the lease expires and another worker can pick up the message.
- **Renew leases for long-running work**: Run a background heartbeat goroutine (e.g., every 7–8 seconds for a 10s lease, cancelled via `context.WithCancel` when work finishes) calling `RENEWLEASE_<QueueName>`:
  ```sql
  SELECT SpannerNewLeaseToken, SpannerLeaseExpirationTimestamp
  FROM RENEWLEASE_OrderTasks(spanner_lease_token => @leaseToken);
  ```
  - Handle renewal responses carefully:
    - Valid token → returns a row with the new `SpannerNewLeaseToken` (use the latest token on subsequent renewals).
    - Expired/unparseable token → returns **no rows** (stop work / assume another worker may take over).
    - Already acknowledged / un-renewable → returns a row with `SpannerNewLeaseToken IS NULL`.
- **Always `defer iter.Stop()`** on the streaming `RECEIVE_` iterator and handle reconnects cleanly when `max_duration` elapses.

## 4. Acknowledge (Transactional `DELETE` with `ASSERT_ROWS_MODIFIED 1`)

Acknowledge a message by deleting it in the same `ReadWriteTransaction` as your result write, using `ASSERT_ROWS_MODIFIED 1`:

```go
_, err := client.ReadWriteTransaction(ctx, func(ctx context.Context, txn *spanner.ReadWriteTransaction) error {
    if _, err := txn.Update(ctx, spanner.Statement{
        SQL:    "UPDATE Orders SET Status = 'COMPLETED' WHERE OrderId = @orderId",
        Params: map[string]any{"orderId": orderID},
    }); err != nil {
        return err
    }
    _, err := txn.Update(ctx, spanner.Statement{
        SQL:    "DELETE FROM OrderTasks WHERE OrderId = @orderId AND TaskId = @taskId ASSERT_ROWS_MODIFIED 1",
        Params: map[string]any{"orderId": orderID, "taskId": taskID},
    })
    return err
})
```

- **`ASSERT_ROWS_MODIFIED 1` guards against duplicate commits**: If a lease expired and another worker already acknowledged the task, the delete fails with a query error instead of silently committing duplicate state changes.

## 5. Best Practices & Pitfalls

1. **Keep payloads small (< 4 KB)**: Queues are for lightweight triggers, keys, and metadata — store large blobs/documents in a regular Spanner table or GCS and pass the reference key in `Payload`.
2. **Never do slow work inside a `ReadWriteTransaction`**: Receive the message, execute slow/external work *outside* any transaction (renewing the lease as needed), then open a short `ReadWriteTransaction` to write results and `DELETE ... ASSERT_ROWS_MODIFIED 1`.
3. **Make consumers idempotent**: Network drops during ack/commit can still cause at-least-once redelivery. Guard external side effects (payments, emails, third-party APIs) with idempotency keys.
4. **Do not enforce global queue ordering**: Global ordering creates hotspots. When strict ordering *per entity* is required, pair entity-keyed work tables with wake-up queue messages and jittered retries when an entity is busy.
5. **Spanner Queues vs. Change Streams**:
   - Use **Spanner Queues** for transactional task execution, scheduled/delayed jobs, and pull-based worker pools with leases.
   - Use **Change Streams** for CDC, audit logs, search/analytics indexing, and fanning out table mutations to downstream systems (Dataflow, Pub/Sub, BigQuery).
