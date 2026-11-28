# Query Performance, Cost Control & SQL Best Practices

## 1. Controlling Scan Cost (Bytes Billed & Slots)

### Never `SELECT *`
BigQuery stores each column separately. `SELECT *` scans every column in the table (including wide `JSON`/`STRING`/`BYTES` blobs).
- Always list only required columns.
- Even `SELECT * EXCEPT(BigBlob)` avoids scanning `BigBlob`, **but** still breaks silently or adds surprise cost whenever new wide columns are added to the table — explicit column lists are safer.
- To sample rows without paying for a query, use the **Tabledata list / preview API** (`table.Read(ctx)` in Go or Preview in Console) rather than `SELECT * ... LIMIT 10`.

### `LIMIT` Does NOT Reduce Cost
```sql
-- BAD: Still scans ALL bytes of all selected columns in the table!
SELECT EventId, Payload FROM analytics.Events LIMIT 10;
```
Only partition filters, clustering filters, and explicit column projection reduce scanned bytes.

### Preserve Partition Pruning
Never wrap the partition column in a function or expression in `WHERE`:

```sql
-- BAD: Disables partition pruning on EventTime!
WHERE DATE(EventTime) = '2026-11-28'

-- GOOD: Sargable range predicate enables partition pruning
WHERE EventTime >= TIMESTAMP('2026-11-28 00:00:00+00')
  AND EventTime < TIMESTAMP('2026-11-29 00:00:00+00')
```

- Avoid filtering a partition column by a dynamic subquery (e.g., `WHERE EventDate = (SELECT MAX(EventDate) FROM ...)`) unless you verify pruning — BigQuery often cannot prune partitions at compile time for non-constant subqueries. Prefer scripting (`DECLARE max_date DATE DEFAULT (...);`) or passing a Go parameter.

### Cost Guardrails (`MaxBytesBilled` & `DryRun`)
- Always set `QueryConfig.MaxBytesBilled` on programmatic queries (especially anything triggered by users, APIs, or ad-hoc parameters) so an accidental full scan fails before incurring a huge bill.
- Run `DryRun: true` before executing dynamic or expensive queries to inspect `TotalBytesProcessed`.

## 2. Joins, Aggregations & Sorting

- **Filter early**: Push `WHERE` predicates into CTEs/subqueries before joining so less data is shuffled across slots.
- **Order joins largest-to-smallest** (when joining 3+ tables, place the largest table first, followed by the smallest, then decreasing size — helps BigQuery's broadcast join optimization).
- **Avoid Cartesian / `CROSS JOIN` explosions**: Always verify join keys are unique on at least one side; accidental many-to-many joins cause massive slot spikes and `Resources exceeded` errors.
- **Prefer `INT64` / `BYTES` join keys** over long `STRING` keys on multi-billion-row joins where practical.
- **Use approximate aggregations for massive cardinalities**: `APPROX_COUNT_DISTINCT(UserId)` and `APPROX_QUANTILES(...)` use far fewer slots and memory than exact `COUNT(DISTINCT ...)` and `PERCENTILE_CONT`.
- **Put `ORDER BY` only at the outermost query** (or inside window functions): Sorting inside intermediate CTEs wastes slots and is discarded by subsequent stages.
- **Use `QUALIFY` for top-N per group**: Cleaner and often more efficient than wrapping a `ROW_NUMBER()` subquery:
  ```sql
  SELECT TenantId, OrderId, CreatedAt
  FROM analytics.Orders
  WHERE OrderDate >= @startDate
  QUALIFY ROW_NUMBER() OVER (PARTITION BY TenantId ORDER BY CreatedAt DESC) = 1
  ```
- **Avoid `SELECT DISTINCT` as a band-aid** for broken joins — fix the join cardinality instead.

## 3. Query Result Caching

BigQuery caches query results for ~24 hours (free on cache hits), **unless** caching is busted by:
- Non-deterministic functions like `CURRENT_TIMESTAMP()`, `NOW()`, `RAND()`. Pass a rounded/bucketed `@asOfTime` parameter from Go if you want repeatable queries to hit cache.
- Destination tables (`QueryConfig.Dst` set) or `DisableQueryCache: true`.
- Underlying table mutations (streaming buffer or DML updates).

## 4. DML & `MERGE` Best Practices

- **Never run single-row `INSERT`, `UPDATE`, or `DELETE` DML in a loop**: BigQuery is optimized for large set-based operations; single-row DML hits concurrency quotas, rewrites entire data blocks, and destroys performance.
- **Batch mutations via `MERGE`**: Stage incoming changes into a temporary/staging table (via Load Job or Storage Write API), then run a single partition-pruned `MERGE` into the target table:
  ```sql
  MERGE analytics.Users AS T
  USING staging.UserUpdates AS S
  ON T.UserId = S.UserId
    AND T.UpdatedDate >= @minDate -- prune target partitions!
  WHEN MATCHED THEN UPDATE SET T.Email = S.Email, T.UpdatedAt = S.UpdatedAt
  WHEN NOT MATCHED THEN INSERT (UserId, Email, UpdatedAt, UpdatedDate)
    VALUES (S.UserId, S.Email, S.UpdatedAt, DATE(S.UpdatedAt));
  ```
- **Always include a partition filter on the target table in `MERGE`/`UPDATE`/`DELETE`** — otherwise BigQuery scans and locks the entire target table.
- **Drop whole partitions instead of `DELETE`**: Use `TRUNCATE TABLE` or partition expiration / `DELETE ... WHERE PartitionDate = @d` (whole-partition deletes are metadata-only and free/instant).

## 5. Modern GoogleSQL Idioms

- **`GROUP BY ALL`** reduces column-list drift in wide aggregations.
- **`UNION ALL BY NAME`** prevents silent column-order bugs when unioning evolving tables.
- **Pipe syntax (`|>`)** is supported in GoogleSQL for readable top-to-bottom analytical pipelines when preferred by the team.
