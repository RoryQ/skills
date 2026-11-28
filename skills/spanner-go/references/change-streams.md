# Spanner Change Streams

Spanner Change Streams track and stream data changes (inserts, updates, deletes) in near real time for CDC, audit logging, search/cache invalidation, BigQuery/analytics ingestion, and event-driven fan-out.

## 1. DDL Configuration Best Practices

```sql
CREATE CHANGE STREAM OrderChanges
FOR Orders(Status, TotalCents, UpdatedAt), OrderItems
OPTIONS (
  retention_period = '24h',
  value_capture_type = 'NEW_ROW_AND_OLD_VALUES',
  exclude_ttl_deletes = true
);
```

### Choosing Options Carefully
- **Watch only what you need**: Prefer `FOR TableA(Col1, Col2), TableB` over `FOR ALL`. Tracking every column or high-churn tables (e.g., session/heartbeat/queue tables) wastes storage, compute, and downstream bandwidth.
- **`value_capture_type`** (pick the smallest mode your consumers need):
  - `OLD_AND_NEW_VALUES` (default): Captures only modified columns (old + new values) + primary keys. Lowest overhead for diff-based consumers.
  - `NEW_VALUES`: Only modified columns' new values + primary keys. Smallest footprint when old values aren't needed.
  - `NEW_ROW`: Full new row (all watched columns) on every change. Useful when consumers need complete entity state without querying back.
  - `NEW_ROW_AND_OLD_VALUES`: Full new row plus old values of modified columns. Highest storage/bandwidth cost — use only when both are required.
- **`retention_period`**: Default is `24h` (configurable from `24h` up to `7d`). Size it to cover your longest expected consumer outage/deployment window, not larger — longer retention increases Spanner storage costs.
- **Filter noise at the source**:
  - Set `exclude_ttl_deletes = true` unless downstream systems specifically need to react to background `ROW DELETION POLICY` expirations (prevents sudden delete storms).
  - Use `exclude_insert`, `exclude_update`, or `exclude_delete` when a consumer only cares about specific mutation types.

## 2. Consuming Change Streams

### Preferred Architecture: Dataflow Connector
For production pipelines (Spanner → Pub/Sub, BigQuery, GCS, Kafka, or another database), **prefer Google's managed Dataflow Spanner Change Streams connector** over writing a custom Go consumer. It handles partition splits/merges, checkpointing, watermarking, and exactly-once/at-least-once scaling out of the box.

### Custom Go Consumer (When Direct Reading Is Required)
If you read a change stream directly in Go via `READ_<ChangeStreamName>(...)`:
1. **Handle partition lifecycle**: Spanner splits and merges partitions dynamically. Your consumer must track `child_partitions_record` records, spawn readers for new child partition tokens, and checkpoint `heartbeat_record` timestamps per partition in a durable metadata store.
2. **Use `Single()` streaming queries with `defer iter.Stop()`**: Change stream reads are long-lived streaming queries — handle stream restarts from the last checkpointed timestamp on transient errors or deadlines.
3. **Guarantee idempotent downstream processing**: Change streams guarantee **at-least-once** delivery and **per-key commit-timestamp ordering** (not global ordering across keys). Consumers must deduplicate or apply updates idempotently using `(primary_key, commit_timestamp, record_sequence)`.
4. **Keep `heartbeat_milliseconds` reasonable**: Set a heartbeat interval (e.g., 5,000–10,000 ms) so idle partitions still advance checkpoints and don't force re-reading from stale timestamps after a restart.

## 3. Operational & Schema Evolution Notes

- **Dropping watched columns/tables**: Alter the change stream (`ALTER CHANGE STREAM ... SET FOR ...`) to stop watching a column or table before dropping it.
- **Large bulk backfills (PDML)**: Remember that `PartitionedUpdate` writes emit change stream records! Plan downstream capacity or use a separate stream/filter if backfilling millions of rows.
- **Change Streams vs. Spanner Queues**:
  - Use **Change Streams** for asynchronous CDC, audit trails, cache/search sync, and multi-consumer fan-out decoupled from the write path.
  - Use **Spanner Queues** when you need explicit transactional task enqueueing, delayed `DeliverTime`, pull-based worker leases, and transactional `ACK` (`DELETE ... ASSERT_ROWS_MODIFIED 1`).
