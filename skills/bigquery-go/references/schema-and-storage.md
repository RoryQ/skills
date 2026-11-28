# Schema Design, Partitioning, Clustering & Storage

## 1. Partitioning

Partitioning divides a table into segments so queries with a partition filter skip irrelevant data completely (reducing both **bytes billed** and **slot time**).

```sql
CREATE TABLE analytics.Events (
  EventId STRING NOT NULL,
  TenantId STRING NOT NULL,
  EventType STRING NOT NULL,
  EventTime TIMESTAMP NOT NULL,
  Payload JSON,
)
PARTITION BY DATE(EventTime)
CLUSTER BY TenantId, EventType
OPTIONS (
  require_partition_filter = true,
  partition_expiration_days = 365
);
```

### Partitioning Guidelines
- **Partition large time-series/event tables** (typically > 1 GB and growing): Use `DATE` / `TIMESTAMP` / `DATETIME` column partitioning (daily by default; hourly only for very high volume, monthly/yearly for multi-decade tables).
- **Watch the 10,000-partition limit** per table (hourly partitions cover ~1.1 years; daily covers ~27 years).
- **Set `require_partition_filter = true`** on large partitioned tables so accidental full-table scans fail fast at query validation time instead of scanning terabytes.
- **Set `partition_expiration_days`** for ephemeral/rolling data so BigQuery automatically drops expired partitions at zero DML cost.
- **Avoid tiny partitions** (many partitions < 1 GB each): Too many tiny partitions hurt metadata overhead and scan efficiency — coarsen granularity (e.g., `MONTH`) or rely on clustering instead.
- **Prefer column-based partitioning over ingestion-time (`_PARTITIONTIME`)** when rows carry a meaningful event timestamp, unless data arrives out-of-order and downstream consumers strictly want arrival-time windows.

## 2. Clustering

Clustering sorts data blocks within each partition (or whole table) by up to **4 columns**, enabling block pruning and faster `GROUP BY` / `JOIN` / `WHERE` execution.

- **Column order matters**: Put columns in order of most frequently filtered (equality/IN filters first, range filters after). Example: `CLUSTER BY TenantId, EventType, UserId`.
- **Combine partitioning + clustering**: Partition by time (`DATE(EventTime)`), cluster by high-cardinality entity/filter keys (`TenantId`, `UserId`).
- **Auto-reclustering is free**: BigQuery re-clusters tables automatically in the background at no extra compute cost.
- **Clustering costs are estimated conservatively**: On-demand dry-runs may report the full partition size even though actual billed bytes are lower after block pruning.

## 3. Denormalization with `STRUCT` & `ARRAY`

BigQuery is a columnar analytical store where **denormalized nested/repeated columns (`STRUCT` and `ARRAY<STRUCT<...>>`)** avoid expensive distributed shuffles/joins:

```sql
CREATE TABLE analytics.Orders (
  OrderId STRING NOT NULL,
  CustomerId STRING NOT NULL,
  OrderDate DATE NOT NULL,
  Items ARRAY<STRUCT<
    Sku STRING,
    Quantity INT64,
    UnitPriceCents INT64
  >>,
)
PARTITION BY OrderDate
CLUSTER BY CustomerId;
```

- **Use `ARRAY<STRUCT<...>>`** for tightly coupled 1-to-many child records (e.g., order line items, event attributes) that are usually queried alongside the parent.
- **Keep slowly changing / large shared dimensions normalized** (e.g., product catalog, customer directory) when many tables reference them and updates are frequent — avoid duplicating large mutable dimension blobs across billions of fact rows.
- **Watch row size limits**: Individual BigQuery rows have a 100 MB limit (and practical performance degrades well before that — avoid unbounded arrays on a single row).

## 4. Storage Billing Models & Lifecycle

- **Logical vs. Physical bytes**: Datasets can be billed on **logical** (uncompressed) or **physical** (compressed + time travel + fail-safe) bytes. Physical billing is often much cheaper for highly compressible/append-only tables, **except** on high-churn tables with frequent `UPDATE`/`DELETE`/`MERGE` (which inflate time-travel and fail-safe storage).
- **Long-term storage**: Partitions untouched for **90 consecutive days** automatically drop to ~50% storage price. Running unnecessary `UPDATE`/`MERGE` statements over old partitions resets the 90-day clock!
- **Time travel window**: Default is 7 days (configurable 2–7 days). Under physical storage billing, shortening `max_time_travel_hours` on high-churn staging/temp tables can significantly cut storage cost.

## 5. Schema Evolution

- **Safe online changes**: Adding `NULLABLE` or `REPEATED` columns, relaxing `REQUIRED` → `NULLABLE`, widening numeric types (`INT64` → `FLOAT64`/`NUMERIC` via `ALTER COLUMN SET DATA TYPE` where supported).
- **Breaking changes**: Renaming columns, changing incompatible types, or changing partitioning/clustering on an existing table requires creating a new table (or `CREATE OR REPLACE TABLE ... AS SELECT ...` / view abstraction) and migrating consumers cleanly.
- **Use views as a stable contract** when downstream teams/dashboards query shared tables so underlying table migrations don't break consumers.
