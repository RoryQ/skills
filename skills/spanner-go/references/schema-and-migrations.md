# Schema Design, Indexing & Zero-Downtime Migrations

## 1. Primary Key Design & Hotspot Prevention

Spanner splits data lexicographically by primary key across servers. Sequential writes to adjacent keys concentrate load on a single split, causing **hotspotting** (high latency, CPU saturation, throttled writes).

### Avoid These Leading Key Columns
- Auto-incrementing / monotonically increasing integers (`1, 2, 3...`).
- Timestamps (`CreatedAt`, `UpdatedAt`) or time-ordered UUIDs (UUIDv1, UUIDv6, UUIDv7, ULID) as the **first** key column.
- Low-cardinality columns (e.g., `Status`, `Region`, `IsActive`) as the sole or leading key column in high-write tables.

### Recommended Key Patterns
- **UUIDv4** (`STRING(36)` or `BYTES(16)`): Uniformly distributed across splits.
- **Bit-reversed positive sequences** (when integer IDs are required):
  ```sql
  CREATE SEQUENCE OrderSeq OPTIONS (sequence_kind = 'bit_reversed_positive');

  CREATE TABLE Orders (
    OrderId INT64 NOT NULL DEFAULT (GET_NEXT_SEQUENCE_VALUE(SEQUENCE OrderSeq)),
    CustomerId STRING(36) NOT NULL,
    CreatedAt TIMESTAMP NOT NULL OPTIONS (allow_commit_timestamp = true),
  ) PRIMARY KEY (OrderId);
  ```
- **Composite keys with high-cardinality prefix**: `(TenantId, CreatedAt DESC, EventId)` is safe **if** writes are spread across many `TenantId`s (watch out for "whale" tenants).
- **Hash prefix / shard key**: If a single entity has extreme write volume, prepend a bounded hash/shard column `ShardId INT64` (`0..N-1`) and fan out reads across shards when needed.
- **Swap key order for time-series**: Use `(DeviceId, EventTimestamp DESC)` instead of `(EventTimestamp, DeviceId)`.

## 2. Table Interleaving

Interleaving physically co-locates child rows with their parent row on the same split, making parent-child joins and reads dramatically faster (no cross-split network hops).

```sql
CREATE TABLE Customers (
  CustomerId STRING(36) NOT NULL,
  Email STRING(256) NOT NULL,
) PRIMARY KEY (CustomerId);

CREATE TABLE Orders (
  CustomerId STRING(36) NOT NULL,
  OrderId STRING(36) NOT NULL,
  TotalCents INT64 NOT NULL,
) PRIMARY KEY (CustomerId, OrderId),
  INTERLEAVE IN PARENT Customers ON DELETE CASCADE;
```

### Interleaving Guidelines
- **Use interleaving when**: Child rows are almost always accessed together with their parent, share the parent's lifecycle, and the parent's subtree stays reasonably sized (well under the 8 GiB split limit; aim for < hundreds of MB per parent).
- **Do NOT interleave when**:
  - A single parent can accumulate millions of child rows (causes huge splits that can't split cleanly or hotspotting on the parent).
  - Child rows are frequently queried independently across parents.
  - Hierarchy depth exceeds 7 levels (Spanner hard limit).
- **`ON DELETE CASCADE` vs `ON DELETE NO ACTION`**: Choose explicitly. `CASCADE` is convenient but deleting a parent with tens of thousands of children can hit transaction mutation limits (80,000 mutations / 100 MB).
- **`INTERLEAVE IN` (without `PARENT`)**: Gives physical co-location without foreign-key existence enforcement or cascade semantics.

### Foreign Keys vs. Interleaving
Foreign Keys carry higher runtime cost in Spanner than in single-node databases (Postgres/MySQL), so they require clear justification:
- **Distributed write & lock cost**: Enforced FKs add cross-split reads/lock checks on referenced parent rows during writes and deletes, increasing tail latency and abort rates on hot parent rows.
- **Hidden backing indexes**: Spanner automatically creates backing indexes for FK columns when no suitable index exists, adding write amplification, storage, and mutation-limit consumption.
- **Choosing the right approach**:
  1. Use **`INTERLEAVE IN PARENT`** for true parent-child hierarchies (gives co-location *and* lifecycle integrity without cross-split hops).
  2. Consider **application-level integrity** (or `NOT ENFORCED` for informational constraints) on high-write tables where cross-split lock checks are undesirable.
  3. Use an **enforced Foreign Key** (`ON DELETE CASCADE`, `ON DELETE SET NULL`, or `ON DELETE NO ACTION`) when database-level referential integrity is genuinely required across non-interleaved tables and the write/lock overhead is acceptable. Avoid adding a redundant manual secondary index that duplicates an FK's backing index.

## 3. Secondary Indexes

Secondary indexes are stored as separate distributed tables sorted by the indexed columns — **they can hotspot just like primary keys**, and every write to an indexed row must update both the base table and every index (often across splits via 2PC).

### Index Best Practices
- **Justify each index with a concrete query**: Avoid adding indexes speculatively "just in case". Every secondary index should serve a concrete query whose scan cost cannot be met by the primary key or interleaving.
- **Avoid indexing raw monotonic timestamps** on high-write tables. Prefix with a high-cardinality column (e.g., `(CustomerId, CreatedAt DESC)`), or use a sharded index key.
- **Use `STORING` for index-only scans**: If a query selects a few non-key columns, include them in `STORING (...)` to avoid expensive back-joins to the base table.
  ```sql
  CREATE INDEX OrdersByCustomerCreatedAt
  ON Orders (CustomerId, CreatedAt DESC)
  STORING (Status, TotalCents);
  ```
  *Trade-off*: `STORING` increases storage and write amplification — only store columns needed by hot queries.
- **Use `NULL_FILTERED` for sparse indexes**: Keeps index size small and avoids hotspotting on `NULL` values when only a subset of rows have a value (e.g., `ActiveToken`, `PendingJobAt`).
  ```sql
  CREATE NULL_FILTERED INDEX UsersByPendingVerification
  ON Users (VerificationToken);
  ```
- **Interleave indexes** on interleaved child tables (`INTERLEAVE IN Customers`) when queries always filter by the parent key — keeps index entries co-located with the parent.
- **Avoid `FORCE_INDEX` hints in application SQL** unless you have verified the optimizer picks a bad plan and you have a comment + plan to revisit it. Forced indexes can silently degrade as data distribution changes.
- **Watch index count**: Every secondary index adds write amplification (each row write also writes index entries) and counts toward the 80,000-mutation per-transaction limit.

## 4. Row Deletion Policies (TTL)

Prefer Spanner's built-in TTL over manual batch delete jobs for expiring data:

```sql
CREATE TABLE Sessions (
  SessionId STRING(36) NOT NULL,
  ExpiresAt TIMESTAMP NOT NULL,
) PRIMARY KEY (SessionId),
  ROW DELETION POLICY (OLDER_THAN(ExpiresAt, INTERVAL 0 DAY));
```

- TTL runs asynchronously in the background (usually within 72 hours of expiration). **Always filter expired rows in application queries** (`WHERE ExpiresAt > CURRENT_TIMESTAMP()`).
- Ensure any interleaved child tables also have compatible deletion policies or `ON DELETE CASCADE`.

## 5. Zero-Downtime DDL & Migrations

Spanner DDL is online (non-blocking for most operations), but breaking schema changes still cause downtime if coupled with application deploys. Always use **expand-and-contract**.

### Safe Single-Step DDL
- Adding a nullable column (`ALTER TABLE T ADD COLUMN Foo STRING(MAX)`).
- Adding a column with a `DEFAULT` expression (note: existing rows only get the default if backfilled or handled in code; check Spanner semantics for `ALTER TABLE ... ADD COLUMN ... DEFAULT`).
- Creating a new table or secondary index (index backfill runs asynchronously in the background).
- Widening a `STRING(N)` / `BYTES(N)` length limit.

### Expand-and-Contract for Breaking Changes

**Adding a `NOT NULL` column to an existing table:**
1. **Expand**: Add the column as nullable (`ADD COLUMN Foo STRING(64)`).
2. **Deploy code**: Write `Foo` on all new/updated rows; handle `NULL` on reads.
3. **Backfill**: Populate existing `NULL` rows using Partitioned DML (`UPDATE T SET Foo = 'default' WHERE Foo IS NULL`) or throttled batched RW transactions.
4. **Contract**: `ALTER TABLE T ALTER COLUMN Foo STRING(64) NOT NULL`.

**Dropping a column or index:**
1. **Deploy code** that no longer reads, writes, or references the column/index (watch out for `SELECT *`!).
2. Wait until old application replicas have fully drained / rolled out.
3. **Drop** the index first (if any references the column), then drop the column.

**Renaming a column or changing its type:**
1. Add the new column (`NewCol`) as nullable.
2. Dual-write both `OldCol` and `NewCol`; read `NewCol` with fallback to `OldCol`.
3. Backfill `NewCol` from `OldCol`.
4. Switch reads to `NewCol` only; stop writing `OldCol`.
5. Drop `OldCol` in a later migration.

### Operational DDL Tips
- **Batch DDL statements** in a single `UpdateDatabaseDdl` call when creating multiple related tables/indexes — Spanner processes them together more efficiently.
- **Avoid running large DDL backfills (new indexes on huge tables) during peak traffic** — index creation consumes CPU on the instance.
- **Never change a primary key in place**: Spanner does not support altering primary keys; create a new table, dual-write, backfill, cut over reads, and drop the old table.

## 6. Proto Bundles, FGAC & Geo-Partitioning

- **Proto Bundles (`CREATE PROTO BUNDLE`)**:
  - Keep individual proto bundles **under 500 KiB** (5 MiB hard limit) to avoid query/memory overhead.
  - Explicitly declare **all nested message types** referenced by columns or DML inside `CREATE PROTO BUNDLE`.
  - Avoid `PROTO -> STRING -> PROTO` round-trips — unknown fields are dropped or unparseable in text format.
- **Fine-Grained Access Control (FGAC)**: Use database roles (`CREATE ROLE`, `GRANT SELECT/INSERT/UPDATE/DELETE`) and row deletion/view restrictions for least-privilege service accounts (including queue and change stream permissions).
- **Geo-Partitioning / Instance Partitions**: For strict data-residency requirements, partition rows by a placement key into regional instance partitions rather than running separate databases, and keep queries scoped to the placement key to avoid cross-region fan-out.
