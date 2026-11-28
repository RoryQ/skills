# Spanner Graph (Property Graphs & GQL)

Spanner Graph layers ISO Graph Query Language (GQL) directly on top of relational Spanner tables via `CREATE PROPERTY GRAPH`, executed through the standard `cloud.google.com/go/spanner` `Query()` API.

## 1. Schema Design: Schematized vs. Schemaless

- **Schematized (default recommendation)**: Declare explicit node tables, edge tables, labels, and typed properties in DDL. Gives strong type enforcement, native Spanner types, and better query optimization.
- **Schemaless**: Store flexible attributes in `JSON` columns when properties change frequently. Add `CHECK` constraints on underlying tables for mandatory fields so bad data cannot slip in silently.
- **Views as graph overlays**: When adding graph queries over an existing relational schema without altering base tables, project SQL views with clean primary/foreign key columns into `CREATE PROPERTY GRAPH`.

## 2. Keys, Interleaving & Indexes

Spanner Graph inherits all relational Spanner storage rules:

- **No hotspotting keys**: Use UUIDv4, bit-reversed sequences, or hashed keys for node and edge primary keys — never raw timestamps or auto-incrementing integers as the leading key column.
- **Unique multi-edges**: If multiple edges can exist between the same `(SourceId, DestId)` pair, include a unique `EdgeId` (or timestamp + UUID) in the edge table's primary key.
- **Interleave edge tables in source nodes** when traversals are primarily outbound (`(a)-[e]->(b)`):
  ```sql
  CREATE TABLE Accounts (
    AccountId STRING(36) NOT NULL,
    OwnerName STRING(256),
  ) PRIMARY KEY (AccountId);

  CREATE TABLE Transfers (
    AccountId STRING(36) NOT NULL,
    ToAccountId STRING(36) NOT NULL,
    TransferId STRING(36) NOT NULL,
    AmountCents INT64 NOT NULL,
  ) PRIMARY KEY (AccountId, TransferId),
    INTERLEAVE IN PARENT Accounts ON DELETE CASCADE;
  ```
  *Watch out for supernodes*: If a single node can accumulate millions of edges, do **not** interleave the edge table under it (risks huge splits and hotspotting).
- **Index reverse traversals**: Outbound edges follow the primary key `(SourceId, ...)`; if queries also traverse incoming edges (`<-[e]-`), create a secondary index on `(ToAccountId, ...)` (with `STORING (...)` for hot edge properties).
- **Expose element keys as properties**: Explicitly expose node/edge primary keys in label property definitions so queries and built-in graph algorithms (shortest path, PageRank, community detection) can return identifiers without extra lookups.

## 3. Writing GQL Queries in Go

Run GQL queries through `client.Single().Query(ctx, stmt)` (or `WithTimestampBound(spanner.ExactStaleness(...))` for read-heavy analytics):

```go
stmt := spanner.Statement{
    SQL: `GRAPH FinanceGraph
          MATCH (src:Account {AccountId: @accountId})-[t:Transfers]->{1,3}(dst:Account)
          WHERE t.AmountCents >= @minAmount
          RETURN dst.AccountId AS DestId, SUM(t.AmountCents) AS TotalCents
          GROUP BY DestId
          ORDER BY TotalCents DESC
          LIMIT @limit`,
    Params: map[string]any{
        "accountId": accountID,
        "minAmount": minAmount,
        "limit":     limit,
    },
}
```

### Query Best Practices
1. **Always bound variable-length traversals**: Use `-{1,3}->` (or another small upper bound) instead of unbounded traversals that can explode combinatorially.
2. **Always parameterize `@params`**: Same plan-caching and SQL-injection rules as GoogleSQL.
3. **Filter early**: Anchor the `MATCH` with a specific node key or selective label/property predicate before expanding multi-hop paths.
4. **Use stale reads for analytics/fraud-exploration queries**: Graph traversals scan many rows; `ExactStaleness(15 * time.Second)` avoids leader hops and lock contention.
5. **Inspect execution plans**: Use `AnalyzeQuery` to confirm traversals use index/PK lookups rather than full node/edge table scans.

## 4. Schema Evolution

- **Update the property graph definition before dropping underlying columns/tables**: Spanner prevents dropping columns or tables still referenced by a `PROPERTY GRAPH`. Use `CREATE OR REPLACE PROPERTY GRAPH` to remove references first, deploy code that no longer queries those properties, and then drop the underlying columns/tables.
