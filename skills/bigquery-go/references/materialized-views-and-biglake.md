# Materialized Views & BigLake / Apache Iceberg

Load this guide only when a task or PR explicitly uses Materialized Views, BigLake external tables, or BigLake Apache Iceberg tables.

## 1. Materialized Views (MVs)

Materialized views precompute query results and allow BigQuery's optimizer to **automatically rewrite** incoming queries against base tables to read the MV instead (smart tuning).

```sql
CREATE MATERIALIZED VIEW analytics.DailyTenantTotals
PARTITION BY OrderDate
CLUSTER BY TenantId
OPTIONS (enable_refresh = true, refresh_interval_minutes = 30)
AS
SELECT
  OrderDate,
  TenantId,
  COUNT(*) AS OrderCount,
  SUM(TotalCents) AS TotalCents
FROM analytics.Orders
GROUP BY OrderDate, TenantId;
```

### Best Practices
- **Target repeated aggregations and filtered joins**: MVs shine for `GROUP BY`, `SUM`/`COUNT`/`MIN`/`MAX`, and filtered aggregations over large append-only tables. Don't create MVs for raw row-level projections or rarely run queries.
- **Align partitioning with the base table**: Partition the MV on the same column as the base table so incremental refreshes only process newly appended partitions.
- **Watch refresh costs**: Frequent refreshes on high-churn tables (with `UPDATE`/`DELETE`/`MERGE` on old partitions) trigger full recomputation and consume slots. Use `max_staleness` if slightly stale reads are acceptable to avoid reading base-table deltas at query time.
- **Drop/update MVs before restructuring base tables**: Always drop or migrate dependent MVs before dropping or incompatibly altering a base table; otherwise background refreshes and queries fail.
- **BigLake Materialized Views**: Supported over BigLake external tables to cache/accelerate frequent queries against GCS Parquet/Iceberg data.

## 2. BigLake & Apache Iceberg Tables

### Choosing Native vs. BigLake Iceberg
- **Use BigQuery Native storage** by default when BigQuery is the primary engine and you want maximum columnar performance, lowest operational friction, and full feature support.
- **Use BigLake Iceberg tables** (Parquet on GCS with BigLake Metastore / Iceberg REST Catalog) when you require **multi-engine interoperability** (Spark, Flink, Trino, Iceberg readers alongside BigQuery) or open-table-format data sovereignty.

### Iceberg Best Practices
- **Never modify GCS files out-of-band**: Always mutate BigLake-managed Iceberg tables through BigQuery DDL/DML (or the registered Iceberg catalog). Writing, overwriting, or deleting Parquet files directly in GCS corrupts metadata tracking and causes query failures or data loss.
- **Rely on automated maintenance**: Let BigQuery handle automatic compaction and snapshot/orphan garbage collection for BigQuery-managed Iceberg tables.
- **Partition and format cleanly**: Keep Parquet row groups and file sizes healthy (avoid millions of tiny files in GCS, which severely degrade scan latency).
