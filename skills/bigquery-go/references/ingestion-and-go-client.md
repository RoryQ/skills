# Ingestion & Go Client Patterns (`cloud.google.com/go/bigquery`)

## 1. Client Lifecycle & Configuration

- **Create clients once per process**: Initialize `*bigquery.Client` and `*managedwriter.Client` at startup, share across goroutines, and `defer Close()` on shutdown. Never create a client per request.
- **Set explicit `Location`** (e.g., `US`, `EU`, `australia-southeast1`) on `bigquery.Client` or `QueryConfig` when working with regional datasets so jobs execute in the right region.
- **Always pass request-scoped `ctx` with a deadline** so hung jobs or streams don't leak goroutines.

## 2. Running Queries in Go

```go
q := client.Query(`
    SELECT EventId, TenantId, EventTime
    FROM analytics.Events
    WHERE EventTime >= @startTime AND EventTime < @endTime
      AND TenantId = @tenantID
`)
q.Parameters = []bigquery.QueryParameter{
    {Name: "startTime", Value: startTime},
    {Name: "endTime", Value: endTime},
    {Name: "tenantID", Value: tenantID},
}
q.MaxBytesBilled = 1 << 30 // 1 GiB guardrail
q.Labels = map[string]string{
    "service": "billing-api",
    "query":   "tenant_events",
}

iter, err := q.Read(ctx)
if err != nil {
    return fmt.Errorf("run events query: %w", err)
}

var results []Event
for {
    var e Event
    err := iter.Next(&e)
    if errors.Is(err, iterator.Done) {
        break
    }
    if err != nil {
        return fmt.Errorf("scan event row: %w", err)
    }
    results = append(results, e)
}
```

### Query & Job Patterns
- **Always use `bigquery.QueryParameter`** (named `@param` or positional `?`) — never `fmt.Sprintf` values into SQL.
- **Use `q.Labels`** with low-cardinality keys (`service`, `env`, `query`) so costs and slot usage are traceable in `INFORMATION_SCHEMA.JOBS` and Cloud Billing exports.
- **Idempotent job retries**: For non-idempotent DDL/DML or load jobs, set a deterministic `q.JobIDConfig` (e.g., `JobID: "load-orders-2026-11-28"`) so retrying after a network timeout does not run the job twice.
- **Dry-run before expensive/dynamic queries**: Set `q.DryRun = true`, call `job, err := q.Run(ctx)`, and inspect `job.LastStatus().Statistics.TotalBytesProcessed`.
- **Nullability & Go types**: Use `bigquery.NullString`, `bigquery.NullInt64`, `bigquery.NullFloat64`, `bigquery.NullBool`, `bigquery.NullTimestamp`, `bigquery.NullDate`, `bigquery.NullJSON`, `civil.Date`, and `*big.Rat` (for `NUMERIC`/`BIGNUMERIC`). Scanning `NULL` into a non-nullable Go scalar fails at runtime.
- **Struct tags**: Use `bigquery:"column_name"` tags on structs scanned by `iter.Next(&s)`.

## 3. Reading Large Result Sets: Storage Read API

Standard `q.Read(ctx)` / `RowIterator` paginates over REST JSON and is slow for millions of rows.
- For large table reads or bulk exports in Go, use the **BigQuery Storage Read API** (`cloud.google.com/go/bigquery/storage/apiv1`):
  - Creates a `ReadSession` with server-side **column projection** (`SelectedFields`) and **row filtering** (`RowRestriction`).
  - Reads multiple **parallel gRPC streams** in **Apache Arrow** or **Avro** format directly from BigQuery storage.
  - Note: `bq.Client.EnableStorageReadClient(ctx)` also accelerates `RowIterator` automatically for large query results!

## 4. Ingestion Patterns

### Option A: GCS Load Jobs (Best for Batch / ETL)
- **Compute is free** for standard load jobs.
- Prefer **Parquet** or **Avro** over CSV/JSON (faster loads, strict schemas, smaller GCS footprint, native `STRUCT`/`ARRAY` support).
- Configure `WriteDisposition` explicitly (`WriteAppend` vs `WriteTruncate`) and use deterministic `JobID` for idempotency.

### Option B: Storage Write API (`bigquery/storage/managedwriter`) (Best for Streaming)
Use `cloud.google.com/go/bigquery/storage/managedwriter` for continuous or high-throughput Go ingestion:

```go
// Reuse managedwriter.Client and ManagedStream across goroutines
ms, err := mwClient.NewManagedStream(ctx,
    managedwriter.WithDestinationTable(managedwriter.TableParentFromParts(project, dataset, table)),
    managedwriter.WithType(managedwriter.DefaultStream),
    managedwriter.WithSchemaDescriptor(protoDescriptor),
)
if err != nil {
    return err
}
defer ms.Close()

// Batch rows (e.g., 1,000–10,000 rows or ~1–5 MB) and pipeline async appends
res, err := ms.AppendRows(ctx, serializedProtoRows)
if err != nil {
    return err
}
// Wait on res.Ready() in a separate goroutine / collector rather than blocking every append
```

#### `managedwriter` Best Practices
1. **Reuse `managedwriter.Client` and `ManagedStream`**: Never open/close a new stream per batch — stream creation has strict quotas and adds handshake latency.
2. **Batch rows**: Buffer rows with a size + time flush trigger (e.g., 1,000–10,000 rows or 1–5 MB, staying under the 10 MB per-request limit) instead of sending 1 row per `AppendRows`.
3. **Pipeline appends asynchronously**: Don't block synchronously on `res.GetResult(ctx)` after every `AppendRows` — track pending `AppendResult`s in a bounded channel/worker so network bandwidth stays saturated.
4. **Pick the right stream type**:
   - **`DefaultStream`**: Highest throughput, no stream-creation quota, at-least-once delivery, data immediately queryable (recommended default).
   - **`CommittedStream`**: Immediate visibility with offset-based exactly-once deduplication.
   - **`PendingStream`**: Two-phase commit — write all batches, call `Finalize`, then `BatchCommitWriteStreams` so data appears atomically.
   - **`BufferedStream`**: Row-level `FlushRows` control for exactly-once streaming pipelines.
5. **Handle `AppendRows` errors & schema evolution**: Enable `managedwriter.WithDataOrigin` / automatic retries, check `RowErrors` in `AppendResult`, and handle `UpdatedSchema` notifications if table columns are added.

### Option C: Legacy `table.Inserter()` (`tabledata.insertAll`)
- **Avoid for new code**: Higher per-GB cost than Storage Write API, best-effort 1-minute deduplication only, and rows in the streaming buffer can block/delay certain exports and table copies.

## 5. Testing BigQuery Go Code

- **Unit test SQL builders & row scanners** with pure Go tests (no GCP credentials required).
- **Validate SQL in CI with `DryRun`**: Against a dev/sandbox project, `DryRun: true` syntax-checks SQL, verifies column types/names, and checks `TotalBytesProcessed` at **zero query cost**.
- **Community BigQuery emulators** (e.g., `bigquery-emulator`) are useful for basic smoke tests, but do **not** faithfully emulate partitioning/clustering pruning, `MaxBytesBilled`, Storage Write API streams, or all GoogleSQL functions — do not rely on an emulator alone for SQL correctness or cost verification.
