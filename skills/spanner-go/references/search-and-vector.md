# Full-Text Search, Vector Search & Hybrid Search

Spanner supports Full-Text Search (FTS), Vector Search (exact KNN and approximate ANN via ScaNN), and server-side Hybrid Search directly in GoogleSQL — avoiding separate search clusters and sync pipelines.

## 1. Full-Text Search (FTS)

Use generated `TOKENLIST` columns with `CREATE SEARCH INDEX` for keyword, phrase, and substring search:

```sql
CREATE TABLE Articles (
  ArticleId STRING(36) NOT NULL,
  Title STRING(MAX) NOT NULL,
  Body STRING(MAX) NOT NULL,
  TitleTokens TOKENLIST AS (TOKENIZE_FULLTEXT(Title)) HIDDEN,
  BodyTokens TOKENLIST AS (TOKENIZE_FULLTEXT(Body)) HIDDEN,
) PRIMARY KEY (ArticleId);

CREATE SEARCH INDEX ArticlesSearchIdx
ON Articles (TitleTokens, BodyTokens)
OPTIONS (sort_order_sharding = true);
```

- **Mark `TOKENLIST` columns `HIDDEN`**: Keeps them out of `SELECT *` and accidental scans while remaining queryable by `SEARCH()` / `SCORE()`.
- **Combine with relational filters**: Put frequently filtered columns (e.g., `TenantId`, `Status`) in the search index's `PARTITION BY` or `ORDER BY` clauses to prune the search space.
- **Let the optimizer pick the index**: Avoid manual `FORCE_INDEX` hints unless diagnosing a specific plan regression.

## 2. Vector Search (KNN & ScaNN ANN)

Store embeddings as `ARRAY<FLOAT32>` (or `ARRAY<FLOAT64>`) with a fixed `vector_length`:

```sql
CREATE TABLE Documents (
  DocId STRING(36) NOT NULL,
  TenantId STRING(36) NOT NULL,
  Embedding ARRAY<FLOAT32>(vector_length=>768),
) PRIMARY KEY (DocId);

CREATE VECTOR INDEX DocumentsEmbeddingIdx
ON Documents (Embedding)
WHERE Embedding IS NOT NULL
OPTIONS (distance_type = 'COSINE', tree_depth = 2, num_leaves = 1000);
```

### Vector Search Best Practices
1. **Always include `WHERE Embedding IS NOT NULL`**: The query optimizer requires an explicit `IS NOT NULL` predicate on the embedding column to use a vector index.
2. **Match the distance function to the index**: Use `APPROX_COSINE_DISTANCE` (for `COSINE`), `APPROX_EUCLIDEAN_DISTANCE` (`EUCLIDEAN`), or `APPROX_DOT_PRODUCT` (`DOT_PRODUCT`) — a mismatch silently bypasses the index or errors.
3. **Use a SQL literal for `LIMIT` in Top-K queries** (or verify pushdown in `AnalyzeQuery`) so the optimizer pushes the limit into the vector scan operator.
4. **Wait for index backfill to finish**: Querying an ANN vector index before its background backfill completes fails with a "no vector index found" error.
5. **Tune recall vs. latency with `num_leaves_to_search`**: Start with a modest value and increase only if recall benchmarks require it; higher values scan more partitions and increase CPU/latency.
6. **Exact KNN vs. ANN**: Use exact KNN (`COSINE_DISTANCE`, no vector index) only for small tables or tightly pre-filtered subsets (e.g., per-user rows); use ANN (`CREATE VECTOR INDEX`) for large corpora.

## 3. Server-Side Hybrid Search

Combine FTS and Vector Search **inside a single GoogleSQL query** rather than issuing two separate client queries and merging results in Go:

- **Filtered Search**: Apply strict keyword (`SEARCH(...)`) or relational filters (`TenantId = @tenantId`) alongside vector scoring.
- **Fusion Search (RRF / Relative Score Fusion)**: Run an FTS CTE and a Vector Search CTE in one query, then combine their ranks (e.g., Reciprocal Rank Fusion `1.0 / (k + rank)`) server-side before returning the final Top-K rows.
- **Use stale reads (`ExactStaleness`)** for search queries whenever slight freshness lag is acceptable to keep search traffic off Paxos leaders.
